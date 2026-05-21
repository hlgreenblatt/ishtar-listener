"""Schema for Ishtar Listener v0.

Locked. Do not change field names or types without updating the frontend
and tests together. The shape of `Analysis` is the public contract that
Phase 2 (NatureLM-audio chain) must continue to satisfy.
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


PatternLabel = Literal[
    "vocal_repetitive",
    "vocal_sparse",
    "movement",
    "ambient_quiet",
    "ambient_busy",
    "mixed",
    "indeterminate",
]


class Observation(BaseModel):
    """Raw measured features. No interpretation."""

    duration_seconds: float
    rms_peak: float
    rms_mean: float
    pitch_hz_median: Optional[float] = None
    pitch_hz_iqr: Optional[float] = None
    onset_count: int
    onsets_per_second: float
    spectral_centroid_hz: float
    repetition_score: float = Field(ge=0.0, le=1.0)
    sample_rate: int


class Analysis(BaseModel):
    """User-facing analysis. The public contract.

    The `backend` field identifies which engine produced this analysis.
    v0 always reports `"dsp-v0"` (local classical DSP). A future Phase 2
    adapter (e.g. NatureLM-audio from Earth Species Project) should set its
    own tag, e.g. `"naturelm-audio-v1"`. See docs/attribution.md.
    """

    clip_id: str
    pet_id: Optional[str] = None
    created_at: datetime
    observed: str
    pattern: PatternLabel
    confidence: float = Field(ge=0.0, le=1.0)
    maybe: str
    mode: Literal["local", "remote"] = "local"
    source: Literal["upload", "url"]
    observation: Observation
    backend: str = "dsp-v0"


class PetProfile(BaseModel):
    """Tracked pet record."""

    pet_id: str
    name: str
    species_hint: Optional[str] = None
    created_at: datetime
    clip_ids: list[str] = Field(default_factory=list)


class PetHistory(BaseModel):
    """Longitudinal view of one pet."""

    profile: PetProfile
    clips: list[Analysis]
    pattern_summary: dict[str, int]
    avg_confidence: float


class CreatePetRequest(BaseModel):
    name: str
    species_hint: Optional[str] = None


class ClaimClipRequest(BaseModel):
    clip_id: str


class UrlRequest(BaseModel):
    url: str
    pet_id: Optional[str] = None
