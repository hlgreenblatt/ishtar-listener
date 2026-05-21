"""Media intake tests. Uses local synthesized fixtures, not the network."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from backend import media


def _make_upload(path: Path, content_type: str = "audio/wav") -> UploadFile:
    data = path.read_bytes()
    headers = Headers({"content-type": content_type})
    return UploadFile(filename=path.name, file=io.BytesIO(data), headers=headers)


def test_ingest_upload_returns_wav(temp_settings, meow_wav):
    upload = _make_upload(meow_wav)
    wav_path, source = asyncio.run(media.ingest_upload(upload))
    try:
        assert source == "upload"
        assert wav_path.exists()
        assert wav_path.suffix == ".wav"
    finally:
        wav_path.unlink(missing_ok=True)


def test_ingest_upload_rejects_oversize(temp_settings, monkeypatch, meow_wav):
    # Squeeze the max_bytes so the real fixture overflows.
    monkeypatch.setattr(temp_settings, "max_bytes", 1024)
    upload = _make_upload(meow_wav)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(media.ingest_upload(upload))
    assert exc.value.status_code == 413


def test_ingest_upload_rejects_bad_mime(temp_settings, meow_wav):
    upload = _make_upload(meow_wav, content_type="application/octet-stream")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(media.ingest_upload(upload))
    assert exc.value.status_code == 415


def test_ingest_url_rejects_non_http(temp_settings):
    with pytest.raises(HTTPException) as exc:
        asyncio.run(media.ingest_url("file:///etc/passwd"))
    assert exc.value.status_code == 422


def test_tools_available():
    # ffmpeg + ffprobe + yt-dlp must be on PATH for the app to start.
    media.assert_tools_available()
