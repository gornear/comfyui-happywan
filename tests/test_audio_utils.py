import pytest
import torch

from nodes import audio_utils


def test_string_passes_through():
    assert audio_utils.normalize_ref_audio("https://x/y.mp3", 0) == "https://x/y.mp3"


def test_short_audio_is_inlined_as_wav():
    waveform = torch.zeros(1, 2, 16000)  # 1 s stereo at 16 kHz
    value = {"waveform": waveform, "sample_rate": 16000}
    uri = audio_utils.normalize_ref_audio(value, 0)
    assert uri.startswith("data:audio/wav;base64,")


def test_oversize_wav_falls_back_to_mp3(monkeypatch):
    # A 1 s stereo clip encodes to ~64 KB of WAV and ~42 KB of MP3, so this
    # limit is exceeded by WAV but met by MP3.
    monkeypatch.setattr(audio_utils, "REF_AUDIO_MAX_BYTES", 50000)
    waveform = torch.zeros(1, 2, 16000)
    value = {"waveform": waveform, "sample_rate": 16000}
    uri = audio_utils.normalize_ref_audio(value, 0)
    assert uri.startswith("data:audio/mpeg;base64,")


def test_oversize_mp3_raises_with_url_alternative(monkeypatch):
    monkeypatch.setattr(audio_utils, "REF_AUDIO_MAX_BYTES", 1)
    waveform = torch.zeros(1, 2, 16000)
    value = {"waveform": waveform, "sample_rate": 16000}
    with pytest.raises(ValueError) as exc:
        audio_utils.normalize_ref_audio(value, 0)
    assert "url" in str(exc.value).lower()


def test_srt_renders_one_cue_per_entry():
    entries = [
        {"text": "first line", "start_ms": 1200, "end_ms": 5500},
        {"text": "second line", "start_ms": 5500, "end_ms": 8000},
    ]
    srt = audio_utils.timed_lyrics_to_srt(entries)
    assert srt == (
        "1\n00:00:01,200 --> 00:00:05,500\nfirst line\n\n"
        "2\n00:00:05,500 --> 00:00:08,000\nsecond line\n"
    )


def test_srt_is_empty_for_missing_entries():
    assert audio_utils.timed_lyrics_to_srt(None) == ""
    assert audio_utils.timed_lyrics_to_srt([]) == ""


def test_mp3_keeps_both_channels_and_duration():
    # A stereo clip must not be downmixed to mono, and its sample count must
    # survive the round trip.
    waveform = torch.zeros(1, 2, 16000)
    waveform[0, 0] = 0.5
    waveform[0, 1] = -0.5
    mp3 = audio_utils._encode_mp3(waveform, 16000)
    import io
    import av

    container = av.open(io.BytesIO(mp3))
    stream = container.streams.audio[0]
    assert stream.channels == 2
    total = sum(frame.samples for frame in container.decode(stream))
    container.close()
    assert total == 16000
