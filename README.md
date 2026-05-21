# Ishtar Listener

**Honest pet-signal listening.** Upload an audio or video clip — or paste a media
URL — and Ishtar reports what she measured. She does not claim to know what an
animal said.

This is **v0**. Classical DSP only (librosa + ffmpeg). No ML, no LLMs, no model
downloads, no external API calls beyond optional media download with `yt-dlp`.

## Inspiration and Attribution

Ishtar Listener was inspired by the [Earth Species Project](https://earthspecies.org/)
and its open bioacoustics work, especially
[NatureLM-audio](https://huggingface.co/EarthSpeciesProject/NatureLM-audio).

Earth Species Project’s work helped frame this project’s core discipline:
listen carefully, surface uncertainty, and avoid pretending to speak for
animals.

**Ishtar Listener v0 does not yet run NatureLM-audio or other ESP models.**
v0 uses local classical DSP only. The API contract is intentionally designed
so a future ESP / NatureLM-audio adapter can satisfy the same `Analysis`
schema. See `docs/attribution.md` for licensing notes.

References:

- Earth Species Project — <https://earthspecies.org/>
- NatureLM-audio model card — <https://huggingface.co/EarthSpeciesProject/NatureLM-audio>
- NatureLM-audio GitHub — <https://github.com/earthspecies/NatureLM-audio>

## Philosophy

> Science → Stewardship → Delight.

- Without science, this becomes projection.
- Without stewardship, this becomes data extraction.
- Without delight, nobody shows up to participate.

Confidence values are honest. The “maybe” line is clearly speculative. The seven
pattern labels are deliberately broad — the goal is to invite curiosity, not to
mint verdicts.

## Quickstart (Docker)

```sh
cp .env.example .env
docker compose up --build
```

Then open <http://localhost:8000>. Drop a clip, or paste a URL.

## Local dev (no Docker)

Requires Python 3.11+, `ffmpeg`, and `ffprobe` on your PATH.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ISHTAR_DATA_DIR=$(pwd)/uploads \
ISHTAR_DOWNLOAD_DIR=$(pwd)/downloads \
uvicorn backend.main:app --reload
```

Then `http://localhost:8000`.

## Two flows

1. **Test mode** — drop a clip, see the analysis. Nothing is associated with a
   pet. Unclaimed clips are swept after `ISHTAR_CLIP_TTL_HOURS` (default 24).
2. **Tracked pet** — create a pet profile, then either claim a fresh clip to it
   from the result panel, or include `pet_id` when posting to `/api/listen`. Pet
   profiles persist indefinitely.

## API

| Method | Path                                | Notes                                  |
| ------ | ----------------------------------- | -------------------------------------- |
| GET    | `/api/health`                       | liveness + version                     |
| POST   | `/api/listen`                       | multipart `file` **or** form `url`     |
| POST   | `/api/listen/url`                   | JSON body `{ "url": "...", "pet_id" }` |
| POST   | `/api/pets`                         | JSON body `{ "name", "species_hint" }` |
| GET    | `/api/pets`                         | list pet profiles                      |
| GET    | `/api/pets/{pet_id}`                | history (profile + clips + summary)    |
| POST   | `/api/pets/{pet_id}/claim-clip`     | JSON body `{ "clip_id" }`              |
| GET    | `/api/clips/{clip_id}`              | fetch a stored analysis                |

## The seven patterns

- `vocal_repetitive` — voiced pitch, dense onsets, strong autocorrelation.
- `vocal_sparse` — voiced pitch, few onsets.
- `movement` — onsets without voiced pitch (rustles, taps, paws).
- `ambient_quiet` — low RMS, no onsets.
- `ambient_busy` — high RMS, high spectral centroid, low onset rate.
- `mixed` — voiced and busy ambient at once.
- `indeterminate` — the honest answer when nothing else fits.

Each label is mapped to a single speculative `maybe` line. Speculative lines
**never name species, pets, or specific behaviors** that aren’t supported by
features.

## Honest limits

- This is classical DSP, not species-aware ML.
- `confidence` is the **margin** from the nearest threshold, normalized to
  `[0, 1]`. A clip sitting right on a boundary gets a low confidence, which is
  the correct answer.
- The companion is intentionally imperfect. She is doing her best.

## Test first

Try uploading a clip of a pet you know. See if her reading is in the right
neighborhood. Then claim the clip and add another. Over time, the history view
shows what changed.

```sh
pytest backend/tests
```

The two fixture WAVs are tiny (~30 KB) and byte-stable, so they’re committed
for reproducibility. `conftest.py` will regenerate them with `numpy` +
`soundfile` if they’re ever missing.

## Roadmap

### Phase 2: ESP / NatureLM-audio adapter

Add NatureLM-audio as an optional backend behind `/api/listen`, preserving
the v0 `Analysis` schema:

```
media → audio → ESP/NatureLM-audio analysis → structured Analysis
```

Any implementation must:

- respect ESP model licenses,
- preserve **“Observation, not translation,”**
- expose uncertainty,
- avoid endangered-species / location misuse,
- clearly label which backend produced the result (the `backend` field on
  `Analysis` exists for exactly this).

The classical DSP pipeline stays as a fallback when the remote chain is
unavailable, with its own backend tag (`dsp-v0`).

### Other planned work

- **Longitudinal pattern analysis.** Trend detection across a pet’s history,
  with honest noise floors. Alerts only when the margin justifies them.
- **Hermes adapter.** Optional integration with the Hermes agent framework.
- **Mobile native client.** React Native or platform-native, sharing the API.
- **On-device inference.** ONNX export for the eventual model layer.

## Contributing

Welcome. The companion SVG is a placeholder; better art is the first easy win.
The threshold table at the top of `backend/analyzer.py` is the easiest knob to
tune. If you add a pattern, you owe it a `maybe` template that doesn’t lie.

## License

MIT. See `LICENSE`.
