"""Shared test setup.

  - Synthesizes two fixtures (silence.wav, meow_short.wav) on first run
    if they aren't already present, so we don't commit binaries.
  - Points the app at a per-session temp data dir, so tests don't touch
    the real uploads/ folder.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

# Point the default settings at a writable tmp location BEFORE any backend
# module is imported. backend.main builds the FastAPI app at import time,
# which constructs Settings() and mkdir()s its data dirs. Without this,
# importing the app on a dev machine tries to create /app/data and fails.
_TEST_ROOT = Path(tempfile.mkdtemp(prefix="ishtar-tests-"))
os.environ["ISHTAR_DEV"] = "0"
os.environ.setdefault("ISHTAR_DATA_DIR", str(_TEST_ROOT / "data"))
os.environ.setdefault("ISHTAR_DOWNLOAD_DIR", str(_TEST_ROOT / "downloads"))

from backend import config  # noqa: E402  (after env tweak)


FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SILENCE_WAV = FIXTURES_DIR / "silence.wav"
MEOW_WAV = FIXTURES_DIR / "meow_short.wav"


def _synth_silence(path: Path) -> None:
    sr = 22050
    audio = np.zeros(int(sr * 1.0), dtype=np.float32)
    sf.write(str(path), audio, sr, subtype="PCM_16")


def _synth_meow(path: Path) -> None:
    """A short, repeating tone-burst with vocal-range pitch. Not a real meow,
    but it lands solidly in the vocal_repetitive band for the analyzer."""
    sr = 22050
    duration = 1.6
    t = np.linspace(0, duration, int(sr * duration), endpoint=False, dtype=np.float32)
    f0 = 620.0  # cat-meow-ish median pitch
    tone = 0.4 * np.sin(2 * np.pi * f0 * t).astype(np.float32)

    # Five evenly-spaced bursts so onsets-per-second and repetition are both high.
    envelope = np.zeros_like(t)
    burst_centers = np.linspace(0.15, duration - 0.15, 5)
    for c in burst_centers:
        envelope += np.exp(-((t - c) ** 2) / (2 * 0.02 ** 2))
    envelope /= envelope.max()
    audio = (tone * envelope).astype(np.float32)
    sf.write(str(path), audio, sr, subtype="PCM_16")


@pytest.fixture(scope="session", autouse=True)
def _ensure_fixtures():
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    if not SILENCE_WAV.exists():
        _synth_silence(SILENCE_WAV)
    if not MEOW_WAV.exists():
        _synth_meow(MEOW_WAV)
    yield


@pytest.fixture()
def temp_settings(tmp_path, monkeypatch):
    """Re-point app settings at a tmp dir for the duration of one test."""
    data_dir = tmp_path / "data"
    download_dir = tmp_path / "downloads"
    monkeypatch.setenv("ISHTAR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("ISHTAR_DOWNLOAD_DIR", str(download_dir))
    monkeypatch.setenv("ISHTAR_CLIP_TTL_HOURS", "24")
    monkeypatch.setenv("ISHTAR_MAX_BYTES", str(25 * 1024 * 1024))
    monkeypatch.setenv("ISHTAR_MAX_SECONDS", "60")
    s = config.reset_settings_for_tests(
        dev=False,
        data_dir=data_dir,
        download_dir=download_dir,
        clip_ttl_hours=24,
        max_bytes=25 * 1024 * 1024,
        max_seconds=60.0,
    )
    yield s
    config._settings = None


@pytest.fixture()
def silence_wav() -> Path:
    return SILENCE_WAV


@pytest.fixture()
def meow_wav() -> Path:
    return MEOW_WAV
