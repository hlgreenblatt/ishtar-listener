# Attribution

Ishtar Listener was inspired by Earth Species Project’s open bioacoustics work.

This repository currently contains no Earth Species Project model weights or
code unless explicitly added later. Ishtar Listener v0 ships classical DSP
only (`backend = "dsp-v0"` on every `Analysis`).

## Earth Species Project resources

- Earth Species Project — <https://earthspecies.org/>
- NatureLM-audio model card — <https://huggingface.co/EarthSpeciesProject/NatureLM-audio>
- NatureLM-audio repository — <https://github.com/earthspecies/NatureLM-audio>

## License note

NatureLM-audio and related ESP assets may carry their own licenses and use
restrictions. **Before integrating any ESP model, dataset, or code, check the
upstream license and attribution requirements directly.** Do not assume the
MIT license that covers this repository extends to upstream ESP artifacts.

When a Phase 2 adapter is added, it should:

- record the ESP component’s license in this file,
- vendor or download model weights according to upstream instructions,
- expose the `backend` field on `Analysis` so users can tell which engine
  produced a given result,
- preserve the project discipline of **observation, not translation** —
  uncertainty surfaces, species identifications remain probabilistic, and
  endangered-species or sensitive-location information is handled with care.
