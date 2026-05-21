"""FastAPI app for Ishtar Listener v0."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, analyzer, media, storage
from .config import get_settings
from .schema import (
    Analysis,
    ClaimClipRequest,
    CreatePetRequest,
    PetHistory,
    PetProfile,
    UrlRequest,
)


log = logging.getLogger("ishtar")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# /app/frontend in the container, /home/maxquasar/ishtar-listener/frontend locally.
FRONTEND_DIR = (Path(__file__).resolve().parent.parent / "frontend").resolve()


async def _ttl_sweep_loop() -> None:
    """Background task: sweep unclaimed clips once per hour."""
    while True:
        try:
            deleted = storage.sweep_expired_clips()
            if deleted:
                log.info("ttl sweep deleted %d unclaimed clip(s)", deleted)
        except Exception:
            log.exception("ttl sweep failed")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    media.assert_tools_available()
    sweep_task = asyncio.create_task(_ttl_sweep_loop())
    try:
        yield
    finally:
        sweep_task.cancel()
        try:
            await sweep_task
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Ishtar Listener",
        version=__version__,
        lifespan=lifespan,
    )

    if settings.dev:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.post("/api/listen", response_model=Analysis)
    async def listen(
        file: Optional[UploadFile] = File(default=None),
        url: Optional[str] = Form(default=None),
        pet_id: Optional[str] = Form(default=None),
    ) -> Analysis:
        """Either upload a file (multipart) OR pass `url` (form or JSON)."""
        if file is None and not url:
            raise HTTPException(status_code=422, detail="provide either `file` or `url`")
        if file is not None and url:
            raise HTTPException(status_code=422, detail="provide only one of `file` or `url`")

        if file is not None:
            wav_path, source = await media.ingest_upload(file)
        else:
            assert url is not None  # for type-checker
            wav_path, source = await media.ingest_url(url)

        try:
            obs, label, confidence, observed, maybe = analyzer.analyze_file(wav_path)
            clip_id = storage.new_clip_id()
            analysis = Analysis(
                clip_id=clip_id,
                pet_id=pet_id,
                created_at=storage._now(),
                observed=observed,
                pattern=label,
                confidence=confidence,
                maybe=maybe,
                mode="local",
                source=source,
                observation=obs,
                backend="dsp-v0",
            )
            storage.save_clip(analysis, wav_path)
            if pet_id:
                claimed = storage.claim_clip(pet_id, clip_id)
                if claimed is None:
                    log.warning("pet_id %s not found; clip saved unclaimed", pet_id)
                    analysis.pet_id = None
            return analysis
        finally:
            wav_path.unlink(missing_ok=True)

    @app.post("/api/listen/url", response_model=Analysis)
    async def listen_url_json(body: UrlRequest) -> Analysis:
        """JSON-body URL variant for clients that prefer JSON over form."""
        return await listen(file=None, url=body.url, pet_id=body.pet_id)

    @app.post("/api/pets", response_model=PetProfile)
    async def create_pet(body: CreatePetRequest) -> PetProfile:
        if not body.name.strip():
            raise HTTPException(status_code=422, detail="name is required")
        return storage.create_pet(body.name, body.species_hint)

    @app.get("/api/pets", response_model=list[PetProfile])
    async def list_pets() -> list[PetProfile]:
        return storage.list_pets()

    @app.get("/api/pets/{pet_id}", response_model=PetHistory)
    async def get_pet(pet_id: str) -> PetHistory:
        h = storage.pet_history(pet_id)
        if h is None:
            raise HTTPException(status_code=404, detail="pet not found")
        return h

    @app.post("/api/pets/{pet_id}/claim-clip", response_model=PetProfile)
    async def claim_clip(pet_id: str, body: ClaimClipRequest) -> PetProfile:
        profile = storage.claim_clip(pet_id, body.clip_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="pet or clip not found")
        return profile

    @app.get("/api/clips/{clip_id}", response_model=Analysis)
    async def get_clip(clip_id: str) -> Analysis:
        a = storage.load_clip(clip_id)
        if a is None:
            raise HTTPException(status_code=404, detail="clip not found")
        return a

    # Static frontend mounted at /. Must come last so /api/* routes win.
    if FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
    else:
        @app.get("/")
        async def root_fallback() -> JSONResponse:
            return JSONResponse({"status": "frontend not bundled", "version": __version__})

    return app


app = create_app()
