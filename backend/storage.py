"""JSON sidecar persistence.

  data_dir/
    clips/<clip_id>.wav
    clips/<clip_id>.json   (Analysis)
    pets/<pet_id>.json     (PetProfile)

Pets persist indefinitely. Clips have a TTL (settings.clip_ttl_hours)
swept by a background task in main.py. Sweeping a clip removes the WAV
and the sidecar; pet profiles keep the clip_id reference so the history
view can mark it as expired without crashing.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .config import get_settings
from .schema import Analysis, PetHistory, PetProfile


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_clip_id() -> str:
    return f"clip_{uuid.uuid4().hex[:16]}"


def new_pet_id() -> str:
    return f"pet_{uuid.uuid4().hex[:12]}"


def clip_wav_path(clip_id: str) -> Path:
    return get_settings().data_dir / "clips" / f"{clip_id}.wav"


def clip_json_path(clip_id: str) -> Path:
    return get_settings().data_dir / "clips" / f"{clip_id}.json"


def pet_json_path(pet_id: str) -> Path:
    return get_settings().data_dir / "pets" / f"{pet_id}.json"


def save_clip(analysis: Analysis, wav_src: Path) -> None:
    """Persist the WAV and the Analysis sidecar."""
    dst_wav = clip_wav_path(analysis.clip_id)
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    if wav_src.resolve() != dst_wav.resolve():
        dst_wav.write_bytes(wav_src.read_bytes())
    clip_json_path(analysis.clip_id).write_text(
        analysis.model_dump_json(indent=2),
        encoding="utf-8",
    )


def load_clip(clip_id: str) -> Optional[Analysis]:
    p = clip_json_path(clip_id)
    if not p.exists():
        return None
    return Analysis.model_validate_json(p.read_text(encoding="utf-8"))


def save_pet(profile: PetProfile) -> None:
    pet_json_path(profile.pet_id).write_text(
        profile.model_dump_json(indent=2),
        encoding="utf-8",
    )


def load_pet(pet_id: str) -> Optional[PetProfile]:
    p = pet_json_path(pet_id)
    if not p.exists():
        return None
    return PetProfile.model_validate_json(p.read_text(encoding="utf-8"))


def list_pets() -> list[PetProfile]:
    base = get_settings().data_dir / "pets"
    if not base.exists():
        return []
    pets = []
    for path in sorted(base.glob("*.json")):
        try:
            pets.append(PetProfile.model_validate_json(path.read_text(encoding="utf-8")))
        except Exception:
            continue
    return pets


def create_pet(name: str, species_hint: Optional[str]) -> PetProfile:
    profile = PetProfile(
        pet_id=new_pet_id(),
        name=name.strip() or "Unnamed",
        species_hint=(species_hint or None),
        created_at=_now(),
        clip_ids=[],
    )
    save_pet(profile)
    return profile


def claim_clip(pet_id: str, clip_id: str) -> Optional[PetProfile]:
    profile = load_pet(pet_id)
    if profile is None:
        return None
    analysis = load_clip(clip_id)
    if analysis is None:
        return None
    if clip_id not in profile.clip_ids:
        profile.clip_ids.append(clip_id)
    # Update the clip with its pet binding.
    analysis.pet_id = pet_id
    clip_json_path(clip_id).write_text(
        analysis.model_dump_json(indent=2),
        encoding="utf-8",
    )
    save_pet(profile)
    return profile


def pet_history(pet_id: str) -> Optional[PetHistory]:
    profile = load_pet(pet_id)
    if profile is None:
        return None
    clips: list[Analysis] = []
    for cid in profile.clip_ids:
        a = load_clip(cid)
        if a is not None:
            clips.append(a)
    clips.sort(key=lambda a: a.created_at, reverse=True)
    pattern_summary: dict[str, int] = {}
    for a in clips:
        pattern_summary[a.pattern] = pattern_summary.get(a.pattern, 0) + 1
    avg_conf = (
        sum(a.confidence for a in clips) / len(clips) if clips else 0.0
    )
    return PetHistory(
        profile=profile,
        clips=clips,
        pattern_summary=pattern_summary,
        avg_confidence=avg_conf,
    )


def sweep_expired_clips() -> int:
    """Delete unclaimed clips older than the configured TTL.

    A clip is "claimed" if any pet's clip_ids list references it.
    Returns the number of clips deleted.
    """
    settings = get_settings()
    cutoff = _now() - timedelta(hours=settings.clip_ttl_hours)
    claimed: set[str] = set()
    for p in list_pets():
        claimed.update(p.clip_ids)

    deleted = 0
    base = settings.data_dir / "clips"
    if not base.exists():
        return 0
    for json_path in base.glob("*.json"):
        try:
            a = Analysis.model_validate_json(json_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if a.clip_id in claimed:
            continue
        if a.created_at < cutoff:
            json_path.unlink(missing_ok=True)
            clip_wav_path(a.clip_id).unlink(missing_ok=True)
            deleted += 1
    return deleted
