"""HTTP-layer tests via FastAPI's TestClient."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main as main_module


@pytest.fixture()
def client(temp_settings):
    # Rebuild the app so it picks up the temp-dir settings.
    app = main_module.create_app()
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "version" in body


def test_listen_upload(client, meow_wav: Path):
    with meow_wav.open("rb") as fh:
        r = client.post(
            "/api/listen",
            files={"file": (meow_wav.name, fh, "audio/wav")},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["clip_id"].startswith("clip_")
    assert body["pattern"] in {
        "vocal_repetitive", "vocal_sparse", "movement", "ambient_quiet",
        "ambient_busy", "mixed", "indeterminate",
    }
    assert 0.0 <= body["confidence"] <= 1.0
    assert body["source"] == "upload"
    assert body["mode"] == "local"
    assert body["backend"] == "dsp-v0"  # v0 must self-identify; not an ESP model
    assert body["maybe"].split()[0] in {"maybe", "perhaps"}


def test_listen_silence_round_trip(client, silence_wav: Path):
    with silence_wav.open("rb") as fh:
        r = client.post(
            "/api/listen",
            files={"file": (silence_wav.name, fh, "audio/wav")},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    # Fetching the clip back should return the same analysis.
    r2 = client.get(f"/api/clips/{body['clip_id']}")
    assert r2.status_code == 200
    assert r2.json()["clip_id"] == body["clip_id"]


def test_listen_requires_input(client):
    r = client.post("/api/listen")
    assert r.status_code == 422


def test_listen_rejects_both_inputs(client, meow_wav: Path):
    with meow_wav.open("rb") as fh:
        r = client.post(
            "/api/listen",
            files={"file": (meow_wav.name, fh, "audio/wav")},
            data={"url": "https://example.com/x.mp3"},
        )
    assert r.status_code == 422


def test_pet_lifecycle(client, meow_wav: Path):
    # Create.
    r = client.post("/api/pets", json={"name": "Test Pet", "species_hint": "cat"})
    assert r.status_code == 200, r.text
    pet = r.json()
    assert pet["pet_id"].startswith("pet_")
    assert pet["clip_ids"] == []

    # Listen + claim.
    with meow_wav.open("rb") as fh:
        r = client.post(
            "/api/listen",
            files={"file": (meow_wav.name, fh, "audio/wav")},
        )
    clip_id = r.json()["clip_id"]
    r = client.post(
        f"/api/pets/{pet['pet_id']}/claim-clip",
        json={"clip_id": clip_id},
    )
    assert r.status_code == 200, r.text
    assert clip_id in r.json()["clip_ids"]

    # History.
    r = client.get(f"/api/pets/{pet['pet_id']}")
    assert r.status_code == 200
    h = r.json()
    assert h["profile"]["pet_id"] == pet["pet_id"]
    assert len(h["clips"]) == 1
    assert h["clips"][0]["clip_id"] == clip_id
    assert h["clips"][0]["pet_id"] == pet["pet_id"]


def test_get_pet_404(client):
    r = client.get("/api/pets/pet_does_not_exist")
    assert r.status_code == 404


def test_get_clip_404(client):
    r = client.get("/api/clips/clip_does_not_exist")
    assert r.status_code == 404


def test_create_pet_requires_name(client):
    r = client.post("/api/pets", json={"name": "  "})
    assert r.status_code == 422
