"""Classical DSP analyzer for Ishtar Listener v0.

No ML. No model downloads. librosa + numpy + scipy only.

Pipeline:
  1. Load audio (mono, 22050 Hz).
  2. Compute features: RMS, pitch (pyin), onsets, spectral centroid,
     and a normalized autocorrelation repetition score.
  3. Classify into one of seven patterns using documented thresholds.
  4. Compute confidence as the margin from the nearest boundary,
     normalized to [0, 1]. If you don't know, you should say so —
     confidence reflects feature clarity, not fabricated certainty.
  5. Build a factual `observed` sentence and a clearly speculative
     `maybe` line.

The architecture leaves room for a Phase 2 path (e.g. NatureLM-audio)
behind the same `Analysis` schema. v0 sets `mode="local"`.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import librosa
import numpy as np

from .schema import Observation, PatternLabel


SAMPLE_RATE = 22050

# Thresholds. Documented up front so a reader can tune them without
# reading the body of `classify`. Bands are intentionally generous —
# v0 prefers honest uncertainty over forced labels.
T_SILENCE_RMS = 0.005         # below this, treat as silence-ish
T_QUIET_RMS = 0.02            # below this, ambient_quiet candidate
T_LOUD_RMS = 0.15             # above this, ambient_busy candidate
T_ONSETS_REPETITIVE = 2.0     # onsets/sec for vocal_repetitive
T_ONSETS_SPARSE = 0.4         # onsets/sec for vocal_sparse (lower bound)
T_REPETITION_STRONG = 0.45    # autocorrelation peak height
T_PITCH_VOCAL = 80.0          # need at least this much voiced pitch (Hz)
T_CENTROID_BUSY = 3000.0      # high-centroid energy → busy ambient


# Speculative `maybe` templates. Edit freely. NEVER mention species,
# named pets, or specific behaviors that aren't supported by features.
MAYBE_TEMPLATES: dict[PatternLabel, str] = {
    "vocal_repetitive": "maybe a request is being made, repeatedly",
    "vocal_sparse": "maybe someone called out once",
    "movement": "maybe paws are involved",
    "ambient_quiet": "perhaps everyone is resting, or pretending to",
    "ambient_busy": "perhaps the room itself has opinions today",
    "mixed": "maybe more than one thing is happening at once",
    "indeterminate": "perhaps this clip is keeping its own counsel",
}


def _safe_float(x) -> float:
    """librosa returns numpy scalars; coerce to plain float, NaN-safe."""
    if x is None:
        return 0.0
    v = float(x)
    if math.isnan(v) or math.isinf(v):
        return 0.0
    return v


def extract_features(audio: np.ndarray, sr: int) -> Observation:
    """Compute the raw Observation from a mono float32 audio array."""
    if audio.ndim > 1:
        audio = librosa.to_mono(audio)

    duration = float(len(audio) / sr) if sr > 0 else 0.0
    rms = librosa.feature.rms(y=audio)[0]
    rms_peak = _safe_float(np.max(rms)) if rms.size else 0.0
    rms_mean = _safe_float(np.mean(rms)) if rms.size else 0.0

    # Pitch via pyin. Voiced frames only.
    pitch_median: Optional[float] = None
    pitch_iqr: Optional[float] = None
    try:
        f0, voiced_flag, _ = librosa.pyin(
            audio,
            fmin=float(librosa.note_to_hz("C2")),  # ~65 Hz
            fmax=2000.0,
            sr=sr,
        )
        if f0 is not None and np.any(voiced_flag):
            voiced = f0[voiced_flag & np.isfinite(f0)]
            if voiced.size >= 3:
                pitch_median = _safe_float(np.median(voiced))
                q1, q3 = np.percentile(voiced, [25, 75])
                pitch_iqr = _safe_float(q3 - q1)
    except Exception:
        # pyin can fail on very short or pathological inputs.
        # Honesty: leave pitch fields as None.
        pitch_median = None
        pitch_iqr = None

    # Onsets.
    onset_frames = librosa.onset.onset_detect(y=audio, sr=sr, units="frames")
    onset_count = int(len(onset_frames))
    onsets_per_second = onset_count / duration if duration > 0 else 0.0

    # Spectral centroid (mean across frames).
    centroid = librosa.feature.spectral_centroid(y=audio, sr=sr)[0]
    spectral_centroid_hz = _safe_float(np.mean(centroid)) if centroid.size else 0.0

    # Repetition: autocorrelation of the RMS envelope, lag 0.2 – 2.0 s.
    repetition_score = _compute_repetition(rms, sr)

    return Observation(
        duration_seconds=duration,
        rms_peak=rms_peak,
        rms_mean=rms_mean,
        pitch_hz_median=pitch_median,
        pitch_hz_iqr=pitch_iqr,
        onset_count=onset_count,
        onsets_per_second=onsets_per_second,
        spectral_centroid_hz=spectral_centroid_hz,
        repetition_score=repetition_score,
        sample_rate=int(sr),
    )


def _compute_repetition(rms: np.ndarray, sr: int) -> float:
    """Autocorrelate the RMS envelope and return the strongest peak in [0.2, 2.0] s,
    normalized to [0, 1]. librosa's default hop is 512 samples.
    """
    if rms.size < 8:
        return 0.0
    env = rms - np.mean(rms)
    if not np.any(env):
        return 0.0
    ac = np.correlate(env, env, mode="full")
    ac = ac[ac.size // 2:]
    if ac[0] <= 0:
        return 0.0
    ac = ac / ac[0]
    hop = 512
    frame_dt = hop / sr
    lag_min = max(1, int(round(0.2 / frame_dt)))
    lag_max = min(ac.size - 1, int(round(2.0 / frame_dt)))
    if lag_max <= lag_min:
        return 0.0
    window = ac[lag_min:lag_max]
    peak = float(np.max(window)) if window.size else 0.0
    return max(0.0, min(1.0, peak))


def classify(obs: Observation) -> tuple[PatternLabel, float]:
    """Threshold-based classification.

    Returns (label, confidence). Confidence is margin-based: it measures
    how far the salient feature is from the boundary it crossed, normalized
    to [0, 1]. A clip sitting right on a threshold gets low confidence,
    which is the honest answer.
    """
    has_voiced_pitch = (
        obs.pitch_hz_median is not None and obs.pitch_hz_median >= T_PITCH_VOCAL
    )

    # 1. Quiet, no onsets → ambient_quiet.
    if obs.rms_mean < T_QUIET_RMS and obs.onset_count == 0:
        margin = (T_QUIET_RMS - obs.rms_mean) / T_QUIET_RMS
        return "ambient_quiet", _clip01(margin)

    # 2. Loud + high centroid + low onset rate → ambient_busy
    #    (a noisy environment without distinct events).
    if obs.rms_mean >= T_LOUD_RMS and obs.spectral_centroid_hz >= T_CENTROID_BUSY \
            and obs.onsets_per_second < T_ONSETS_REPETITIVE:
        margin = min(
            (obs.rms_mean - T_LOUD_RMS) / T_LOUD_RMS,
            (obs.spectral_centroid_hz - T_CENTROID_BUSY) / T_CENTROID_BUSY,
        )
        return "ambient_busy", _clip01(margin)

    # 3. Voiced + repetitive onsets → vocal_repetitive.
    if has_voiced_pitch and obs.onsets_per_second >= T_ONSETS_REPETITIVE \
            and obs.repetition_score >= T_REPETITION_STRONG:
        margin = min(
            (obs.onsets_per_second - T_ONSETS_REPETITIVE) / T_ONSETS_REPETITIVE,
            (obs.repetition_score - T_REPETITION_STRONG)
            / max(1e-6, 1.0 - T_REPETITION_STRONG),
        )
        return "vocal_repetitive", _clip01(margin)

    # 4. Voiced + sparse onsets → vocal_sparse.
    if has_voiced_pitch and obs.onsets_per_second >= T_ONSETS_SPARSE \
            and obs.onsets_per_second < T_ONSETS_REPETITIVE:
        # Margin: how comfortably we sit inside the sparse band.
        lower = obs.onsets_per_second - T_ONSETS_SPARSE
        upper = T_ONSETS_REPETITIVE - obs.onsets_per_second
        margin = min(lower, upper) / (T_ONSETS_REPETITIVE - T_ONSETS_SPARSE)
        return "vocal_sparse", _clip01(margin)

    # 5. Onsets without pitch → movement (rustling, taps, paws).
    #    Require at least minimal energy — onsets inside a near-silent
    #    noise floor are not "movement," they are just detector artifacts.
    if obs.onset_count >= 2 and not has_voiced_pitch \
            and obs.rms_mean >= T_QUIET_RMS:
        margin = min(1.0, obs.onsets_per_second / T_ONSETS_REPETITIVE)
        return "movement", _clip01(margin)

    # 6. Vocal AND ambient busy at once → mixed.
    if has_voiced_pitch and obs.onsets_per_second >= T_ONSETS_SPARSE \
            and obs.spectral_centroid_hz >= T_CENTROID_BUSY:
        return "mixed", 0.4

    # 7. Otherwise, be honest.
    return "indeterminate", 0.2


def _clip01(x: float) -> float:
    if x != x:  # NaN guard
        return 0.0
    return max(0.0, min(1.0, float(x)))


def build_observed_sentence(obs: Observation, label: PatternLabel) -> str:
    """Plain-language factual summary. No interpretation."""
    parts: list[str] = []
    parts.append(f"{obs.duration_seconds:.1f} second clip")

    if obs.onset_count == 0:
        parts.append("no clear onsets")
    elif obs.onset_count == 1:
        parts.append("one onset")
    else:
        parts.append(f"{obs.onset_count} onsets")

    if obs.pitch_hz_median is not None:
        parts.append(f"median pitch around {obs.pitch_hz_median:.0f} hertz")

    if obs.repetition_score >= T_REPETITION_STRONG:
        parts.append("strong repetition")
    elif obs.repetition_score >= 0.2:
        parts.append("some repetition")

    if obs.rms_mean < T_QUIET_RMS:
        parts.append("quiet overall")
    elif obs.rms_mean >= T_LOUD_RMS:
        parts.append("loud overall")

    return ", ".join(parts) + "."


def analyze_file(path: Path) -> tuple[Observation, PatternLabel, float, str, str]:
    """Top-level analyzer entry point.

    Returns (observation, label, confidence, observed_sentence, maybe_line).
    Raises ValueError if the file can't be loaded or is empty.
    """
    audio, sr = librosa.load(str(path), sr=SAMPLE_RATE, mono=True)
    if audio.size == 0:
        raise ValueError("audio file is empty")
    obs = extract_features(audio, sr)
    label, confidence = classify(obs)
    observed = build_observed_sentence(obs, label)
    maybe = MAYBE_TEMPLATES[label]
    return obs, label, confidence, observed, maybe
