import pytest
from nodes import nodes_video


def test_build_media_orders_first_then_last_then_references():
    media = nodes_video.build_media(
        images=["img"], videos=["vid"], audios=["aud"],
        first_frame="ff", last_frame="lf",
    )
    assert media == [
        {"type": "first_frame", "url": "ff"},
        {"type": "last_frame", "url": "lf"},
        {"type": "reference_image", "url": "img"},
        {"type": "reference_video", "url": "vid"},
        {"type": "reference_audio", "url": "aud"},
    ]


def test_build_media_omits_absent_frames():
    media = nodes_video.build_media([], [], [], None, "lf")
    assert media == [{"type": "last_frame", "url": "lf"}]


def test_build_body_text_to_video_has_no_media_and_no_task_type():
    body = nodes_video.build_body(
        "happywan-prime", "a cat", [],
        {"resolution": "1080P", "ratio": "adaptive", "duration": 5,
         "audio": True, "return_last_frame": False, "output_format": "mp4",
         "watermark": False, "reference_task_type": "auto", "dynamic_range": "sdr"},
    )
    assert body["model"] == "happywan-prime"
    assert body["input"] == {"prompt": "a cat"}
    assert body["parameters"]["reference_task_type"] == "auto"
    assert body["parameters"]["duration"] == 5
    assert "media" not in body["input"]


def test_build_body_reference_sends_media_and_task_type():
    media = [{"type": "reference_image", "url": "img"}]
    body = nodes_video.build_body(
        "happywan-prime", "p", media,
        {"resolution": "720P", "ratio": "16:9", "duration": 5,
         "audio": True, "return_last_frame": True, "output_format": "mov",
         "watermark": True, "reference_task_type": "reference", "dynamic_range": "sdr"},
    )
    assert body["input"]["media"] == media
    assert body["parameters"]["reference_task_type"] == "reference"
    assert body["parameters"]["return_last_frame"] is True
    assert body["parameters"]["output_format"] == "mov"
    assert body["parameters"]["watermark"] is True


def test_build_body_edit_fixes_duration_to_minus_one():
    body = nodes_video.build_body(
        "happywan-prime", "p", [{"type": "reference_video", "url": "v"}],
        {"resolution": "1080P", "ratio": "adaptive", "duration": -1,
         "audio": True, "return_last_frame": False, "output_format": "mp4",
         "watermark": False, "reference_task_type": "edit", "dynamic_range": "sdr"},
    )
    assert body["parameters"]["duration"] == -1
    assert body["parameters"]["reference_task_type"] == "edit"


def test_normalize_video_refuses_local_video():
    class FakeVideo:
        pass
    with pytest.raises(ValueError) as exc:
        nodes_video.normalize_video(FakeVideo(), 0)
    assert "url" in str(exc.value).lower()


def test_normalize_video_passes_string_through():
    assert nodes_video.normalize_video("https://x/y.mp4", 0) == "https://x/y.mp4"
    assert nodes_video.normalize_video("oss://dashscope-instant/a.mp4", 0) == "oss://dashscope-instant/a.mp4"


def test_normalize_audio_refuses_over_long_clip():
    import torch
    waveform = torch.zeros(1, 1, 46 * 16000)  # 46 s at 16 kHz
    value = {"waveform": waveform, "sample_rate": 16000}
    with pytest.raises(ValueError) as exc:
        nodes_video.normalize_audio(value, 0)
    assert "45" in str(exc.value)


def test_normalize_audio_refuses_too_short_clip():
    import torch
    waveform = torch.zeros(1, 1, int(1.9 * 16000))  # 1.9 s at 16 kHz
    value = {"waveform": waveform, "sample_rate": 16000}
    with pytest.raises(ValueError) as exc:
        nodes_video.normalize_audio(value, 0)
    assert "2" in str(exc.value)


def test_normalize_audio_passes_string_through():
    assert nodes_video.normalize_audio("https://x/y.mp3", 0) == "https://x/y.mp3"


def test_run_generation_normalizes_first_frame_tensor(monkeypatch):
    import asyncio
    import torch
    from nodes import client, config

    captured = {}

    async def fake_create(api_key, workspace_id, region, body):
        captured["body"] = body
        return "task-1"

    monkeypatch.setattr(client, "create_task", fake_create)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    params = {
        "api_key_name": "A", "prompt": "p", "resolution": "1080P", "ratio": "adaptive",
        "duration": 5, "audio": True, "return_last_frame": False, "output_format": "mp4",
        "watermark": False, "non_blocking": True, "timeout": 1800, "poll_interval": 10.0,
        "reference_task_type": "auto", "dynamic_range": "sdr",
        "first_frame": torch.rand(1, 64, 64, 3),
        "last_frame": None,
    }
    asyncio.run(nodes_video.run_generation("happywan-prime", "auto", params))
    media = captured["body"]["input"]["media"]
    assert media[0]["type"] == "first_frame"
    assert media[0]["url"].startswith("data:image/")


def test_run_generation_passes_first_frame_string_through(monkeypatch):
    import asyncio
    from nodes import client, config

    captured = {}

    async def fake_create(api_key, workspace_id, region, body):
        captured["body"] = body
        return "task-1"

    monkeypatch.setattr(client, "create_task", fake_create)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    params = {
        "api_key_name": "A", "prompt": "p", "resolution": "1080P", "ratio": "adaptive",
        "duration": 5, "audio": True, "return_last_frame": False, "output_format": "mp4",
        "watermark": False, "non_blocking": True, "timeout": 1800, "poll_interval": 10.0,
        "reference_task_type": "auto", "dynamic_range": "sdr",
        "first_frame": "https://x/y.png",
        "last_frame": None,
    }
    asyncio.run(nodes_video.run_generation("happywan-prime", "auto", params))
    media = captured["body"]["input"]["media"]
    assert media[0]["url"] == "https://x/y.png"


def test_run_generation_returns_task_id_when_wait_times_out(monkeypatch):
    import asyncio
    from nodes import client, config
    from comfy_execution.graph_utils import ExecutionBlocker

    async def fake_create(api_key, workspace_id, region, body):
        return "task-1"

    async def fake_wait(api_key, workspace_id, region, task_id, timeout, poll_interval):
        return {"task_status": "RUNNING"}

    monkeypatch.setattr(client, "create_task", fake_create)
    monkeypatch.setattr(client, "wait_for_task", fake_wait)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    params = {
        "api_key_name": "A", "prompt": "p", "resolution": "1080P", "ratio": "adaptive",
        "duration": 5, "audio": True, "return_last_frame": False, "output_format": "mp4",
        "watermark": False, "non_blocking": False, "timeout": 1800, "poll_interval": 10.0,
        "reference_task_type": "auto", "dynamic_range": "sdr",
        "first_frame": None, "last_frame": None,
    }
    out = asyncio.run(nodes_video.run_generation("happywan-prime", "auto", params))
    assert isinstance(out.result[0], ExecutionBlocker)
    assert isinstance(out.result[1], ExecutionBlocker)
    assert out.result[2] == "task-1"
    assert out.result[3] == "RUNNING"
    assert "Timed out after 1800s" in out.result[0].message


def _params_for(model_id, resolution, ratio, dynamic_range):
    return {
        "model": model_id, "resolution": resolution, "ratio": ratio,
        "dynamic_range": dynamic_range,
    }


def test_validate_refuses_4k_on_standard_model():
    with pytest.raises(ValueError) as exc:
        nodes_video.validate_combination(
            "happywan", _params_for("happywan", "4K", "UHD", "sdr"), True
        )
    assert "happywan-prime" in str(exc.value)


def test_validate_refuses_hdr_without_4k():
    with pytest.raises(ValueError) as exc:
        nodes_video.validate_combination(
            "happywan-prime", _params_for("happywan-prime", "1080P", "16:9", "hdr"), True
        )
    assert "4K" in str(exc.value)


def test_validate_refuses_uhd_without_4k():
    with pytest.raises(ValueError) as exc:
        nodes_video.validate_combination(
            "happywan-prime", _params_for("happywan-prime", "1080P", "UHD", "sdr"), True
        )
    assert "4K" in str(exc.value)


def test_validate_refuses_4k_ratio_on_image_to_video():
    with pytest.raises(ValueError) as exc:
        nodes_video.validate_combination(
            "happywan-prime", _params_for("happywan-prime", "4K", "UHD", "sdr"), False
        )
    assert "image" in str(exc.value).lower()


def test_validate_accepts_a_valid_4k_combination():
    nodes_video.validate_combination(
        "happywan-prime", _params_for("happywan-prime", "4K", "UHD", "hdr"), True
    )


def test_validate_accepts_a_plain_1080p_combination():
    nodes_video.validate_combination(
        "happywan", _params_for("happywan", "1080P", "16:9", "sdr"), True
    )


def test_build_body_sends_dynamic_range():
    body = nodes_video.build_body(
        "happywan-prime", "p", [],
        {"resolution": "4K", "ratio": "UHD", "duration": 5, "audio": True,
         "return_last_frame": False, "output_format": "mp4", "watermark": False,
         "reference_task_type": "auto", "dynamic_range": "hdr"},
    )
    assert body["parameters"]["dynamic_range"] == "hdr"


def test_validate_refuses_mov_at_4k():
    params = _params_for("happywan-prime", "4K", "UHD", "sdr")
    params["output_format"] = "mov"
    with pytest.raises(ValueError) as exc:
        nodes_video.validate_combination("happywan-prime", params, True)
    assert "mov" in str(exc.value)
