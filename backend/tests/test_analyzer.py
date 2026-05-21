"""Analyzer contract tests. No network, no model downloads."""

from __future__ import annotations

from backend import analyzer


def test_silence_is_quiet_or_indeterminate(silence_wav):
    obs, label, conf, observed, maybe = analyzer.analyze_file(silence_wav)
    assert label in {"ambient_quiet", "indeterminate"}
    assert obs.onset_count == 0
    assert 0.0 <= conf <= 1.0
    assert observed.endswith(".")
    assert maybe.split()[0] in {"maybe", "perhaps"}


def test_meowlike_is_vocal(meow_wav):
    obs, label, conf, observed, maybe = analyzer.analyze_file(meow_wav)
    assert label in {"vocal_repetitive", "vocal_sparse"}
    assert obs.onset_count >= 1
    assert obs.pitch_hz_median is not None
    assert 0.0 <= conf <= 1.0
    assert maybe.split()[0] in {"maybe", "perhaps"}


def test_confidence_is_always_in_range(silence_wav, meow_wav):
    for f in (silence_wav, meow_wav):
        _, _, conf, _, _ = analyzer.analyze_file(f)
        assert 0.0 <= conf <= 1.0


def test_maybe_never_names_species(silence_wav, meow_wav):
    """The maybe-line must not hallucinate species or pet names."""
    forbidden = ("cat", "dog", "bird", "fluffy", "whiskers")
    for f in (silence_wav, meow_wav):
        _, _, _, _, maybe = analyzer.analyze_file(f)
        lowered = maybe.lower()
        for term in forbidden:
            assert term not in lowered, f"`maybe` line should not name {term}: {maybe!r}"
