"""Media intake: validate uploads, fetch URLs, extract audio to mono 22050 Hz WAV.

Honest defaults:
  - Pure subprocess, never shell=True.
  - Validate size BEFORE running anything expensive.
  - Validate duration via ffprobe BEFORE running the analyzer.
  - Clean up temp files in the caller's `finally`.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, UploadFile

from .config import get_settings


SourceType = Literal["upload", "url"]

ALLOWED_UPLOAD_PREFIXES = ("audio/", "video/")


def _which_or_die(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise RuntimeError(f"required tool not found on PATH: {tool}")
    return path


def assert_tools_available() -> None:
    """Call from app startup so missing tools fail loud, not at request time."""
    _which_or_die("ffmpeg")
    _which_or_die("ffprobe")
    _which_or_die("yt-dlp")


async def _run(cmd: list[str], timeout: float = 60.0) -> tuple[int, str, str]:
    """Run a subprocess without a shell. Returns (rc, stdout, stderr)."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise HTTPException(status_code=504, detail="media tool timed out")
    return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


async def probe_duration_seconds(path: Path) -> float:
    """ffprobe the duration. Raises 422 if the file isn't decodable."""
    rc, out, err = await _run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json",
            str(path),
        ],
        timeout=15.0,
    )
    if rc != 0:
        raise HTTPException(status_code=422, detail="file is not a decodable media")
    try:
        data = json.loads(out)
        return float(data["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="could not read media duration")


async def extract_audio_to_wav(src: Path, dst: Path) -> None:
    """Decode any audio/video file to mono 22050 Hz WAV at `dst`."""
    rc, _out, err = await _run(
        [
            "ffmpeg",
            "-y",
            "-i", str(src),
            "-vn",
            "-ac", "1",
            "-ar", "22050",
            "-acodec", "pcm_s16le",
            str(dst),
        ],
        timeout=90.0,
    )
    if rc != 0:
        raise HTTPException(
            status_code=422,
            detail=f"audio extraction failed: {err.splitlines()[-1] if err else 'unknown'}",
        )


async def save_upload(upload: UploadFile, dst: Path, max_bytes: int) -> int:
    """Stream an UploadFile to disk, enforcing max_bytes. Returns total bytes."""
    total = 0
    chunk_size = 1024 * 256
    with dst.open("wb") as fh:
        while True:
            chunk = await upload.read(chunk_size)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                fh.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"upload exceeds {max_bytes} bytes",
                )
            fh.write(chunk)
    return total


def validate_upload_mime(content_type: str | None) -> None:
    if not content_type:
        raise HTTPException(status_code=415, detail="missing content-type")
    if not content_type.startswith(ALLOWED_UPLOAD_PREFIXES):
        raise HTTPException(
            status_code=415,
            detail=f"unsupported content-type: {content_type}",
        )


async def ingest_upload(upload: UploadFile) -> tuple[Path, SourceType]:
    """Receive an upload, save it, return (extracted_wav_path, 'upload').

    Caller is responsible for unlinking the returned path when done.
    """
    settings = get_settings()
    validate_upload_mime(upload.content_type)

    suffix = Path(upload.filename or "").suffix or ".bin"
    raw_path = settings.download_dir / f"upload_{uuid.uuid4().hex}{suffix}"

    try:
        await save_upload(upload, raw_path, settings.max_bytes)
        duration = await probe_duration_seconds(raw_path)
        if duration > settings.max_seconds:
            raise HTTPException(
                status_code=422,
                detail=f"clip is {duration:.1f}s; max is {settings.max_seconds:.0f}s",
            )
        wav_path = settings.download_dir / f"clip_{uuid.uuid4().hex}.wav"
        await extract_audio_to_wav(raw_path, wav_path)
    finally:
        raw_path.unlink(missing_ok=True)

    return wav_path, "upload"


async def ingest_url(url: str) -> tuple[Path, SourceType]:
    """Download a media URL with yt-dlp, extract audio, return wav path."""
    if not url or not url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="url must be http(s)")

    settings = get_settings()
    out_template = str(settings.download_dir / f"yt_{uuid.uuid4().hex}.%(ext)s")
    rc, out, err = await _run(
        [
            "yt-dlp",
            "--no-playlist",
            "--no-warnings",
            "-x",
            "--audio-format", "wav",
            "--max-filesize", str(settings.max_bytes),
            "-o", out_template,
            "--print", "after_move:filepath",
            url,
        ],
        timeout=120.0,
    )
    if rc != 0:
        raise HTTPException(
            status_code=422,
            detail=f"url download failed: {(err or out).strip().splitlines()[-1] if (err or out) else 'unknown'}",
        )

    downloaded = Path(out.strip().splitlines()[-1]) if out.strip() else None
    if downloaded is None or not downloaded.exists():
        raise HTTPException(status_code=422, detail="downloaded file not found")

    try:
        duration = await probe_duration_seconds(downloaded)
        if duration > settings.max_seconds:
            raise HTTPException(
                status_code=422,
                detail=f"clip is {duration:.1f}s; max is {settings.max_seconds:.0f}s",
            )
        wav_path = settings.download_dir / f"clip_{uuid.uuid4().hex}.wav"
        await extract_audio_to_wav(downloaded, wav_path)
    finally:
        downloaded.unlink(missing_ok=True)

    return wav_path, "url"
