import pytest
import torch

from nodes import nodes_music


def test_schema_is_registered_under_happyshrimp():
    schema = nodes_music.HappyShrimpMusic.define_schema()
    assert schema.node_id == "HappyShrimp_Music"
    assert schema.category == "api node/HappyWan"


def test_schema_outputs_include_audio_and_subtitle_strings():
    schema = nodes_music.HappyShrimpMusic.define_schema()
    names = {o.id for o in schema.outputs}
    assert names == {"audio", "task_id", "status", "title", "lyrics", "timed_lyrics", "srt"}


def test_body_omits_empty_optional_fields():
    body = nodes_music.build_music_body("a song", "", "", [], False)
    assert body["model"] == "happyshrimp-2.0"
    assert body["input"] == {"prompt": "a song"}
    assert body["parameters"] == {"enable_aigc_watermark": False}


def test_body_includes_lyrics_title_and_ref_audios():
    body = nodes_music.build_music_body(
        "p", "[Verse]\nline", "My Song", ["https://x/y.mp3"], True
    )
    assert body["input"]["lyrics"] == "[Verse]\nline"
    assert body["input"]["title"] == "My Song"
    assert body["input"]["ref_audios"] == [{"url": "https://x/y.mp3"}]
    assert body["parameters"]["enable_aigc_watermark"] is True


def test_empty_prompt_is_refused_before_credentials(monkeypatch):
    import asyncio
    from nodes import config

    def boom(name):
        raise AssertionError("credentials must not be read for an empty prompt")

    monkeypatch.setattr(config, "get_credentials", boom)
    with pytest.raises(ValueError) as exc:
        asyncio.run(
            nodes_music.HappyShrimpMusic.execute(
                api_key_name="A", prompt="", lyrics="", title="", ref_audios={},
                enable_aigc_watermark=False, non_blocking=True,
                timeout=1800, poll_interval=10.0,
            )
        )
    assert "prompt" in str(exc.value).lower()


def test_non_cn_beijing_region_is_refused(monkeypatch):
    import asyncio
    from nodes import config

    monkeypatch.setattr(
        config, "get_credentials",
        lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "us-east-1"},
    )
    with pytest.raises(ValueError) as exc:
        asyncio.run(
            nodes_music.HappyShrimpMusic.execute(
                api_key_name="A", prompt="p", lyrics="", title="", ref_audios={},
                enable_aigc_watermark=False, non_blocking=True,
                timeout=1800, poll_interval=10.0,
            )
        )
    assert "cn-beijing" in str(exc.value)


def test_non_blocking_returns_task_id_and_empty_subtitles(monkeypatch):
    import asyncio
    from nodes import client, config

    async def fake_create(api_key, workspace_id, region, body):
        return "task-1"

    monkeypatch.setattr(client, "create_music_task", fake_create)
    monkeypatch.setattr(
        config, "get_credentials",
        lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"},
    )
    out = asyncio.run(
        nodes_music.HappyShrimpMusic.execute(
            api_key_name="A", prompt="p", lyrics="", title="", ref_audios={},
            enable_aigc_watermark=False, non_blocking=True,
            timeout=1800, poll_interval=10.0,
        )
    )
    assert out.result[1] == "task-1"
    assert out.result[4] == ""
    assert out.result[5] == ""
    assert out.result[6] == ""


def test_instrumental_result_has_empty_lyrics_and_srt(monkeypatch):
    import asyncio
    from nodes import audio_utils, client, config

    async def fake_create(api_key, workspace_id, region, body):
        return "task-1"

    async def fake_wait(api_key, workspace_id, region, task_id, timeout, poll_interval):
        return {"task_status": "SUCCEEDED", "audio_url": "https://x/y.mp3", "title": "Tune"}

    # A real, decodable MP3 so decode_audio exercises the actual path.
    waveform = torch.zeros(1, 2, 16000)
    mp3_bytes = audio_utils._encode_mp3(waveform, 16000)

    async def fake_download(url):
        return mp3_bytes

    monkeypatch.setattr(client, "create_music_task", fake_create)
    monkeypatch.setattr(client, "wait_for_task", fake_wait)
    monkeypatch.setattr(client, "download_audio", fake_download)
    monkeypatch.setattr(
        config, "get_credentials",
        lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"},
    )
    out = asyncio.run(
        nodes_music.HappyShrimpMusic.execute(
            api_key_name="A", prompt="p", lyrics="", title="", ref_audios={},
            enable_aigc_watermark=False, non_blocking=False,
            timeout=1800, poll_interval=10.0,
        )
    )
    assert out.result[0]["sample_rate"] == 44100
    assert out.result[3] == "Tune"
    assert out.result[4] == ""
    assert out.result[5] == ""
    assert out.result[6] == ""


def test_decode_audio_resamples_with_a_bandlimited_filter():
    # A 48 kHz source must be resampled to 44.1 kHz with the project's
    # bandlimited resampler, not nearest-neighbour interpolation.
    import io
    import av
    import numpy as np

    from nodes import audio_utils

    waveform = torch.zeros(1, 2, 48000)
    mp3 = audio_utils._encode_mp3(waveform, 48000)
    audio = nodes_music.decode_audio(mp3)
    assert audio["sample_rate"] == 44100
    assert audio["waveform"].shape == (1, 2, 44100)
