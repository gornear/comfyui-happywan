from nodes import nodes_image


def test_compute_size_one_to_one_two_megapixels():
    w, h = nodes_image.compute_size("1:1", 2.0, 32)
    assert (w, h) == (1408, 1408)


def test_compute_size_snaps_to_multiple():
    w, h = nodes_image.compute_size("16:9", 2.0, 32)
    assert w % 32 == 0 and h % 32 == 0


def test_compute_size_clamps_extreme_ratio_to_eight_to_one():
    w, h = nodes_image.compute_size("21:9", 2.0, 32)
    assert w / h <= 8.0


def test_compute_size_clamps_total_pixels_to_upper_bound():
    w, h = nodes_image.compute_size("1:1", 4.0, 32)
    assert w * h <= 2048 * 2048


def test_compute_size_clamps_total_pixels_to_lower_bound():
    w, h = nodes_image.compute_size("1:1", 0.25, 32)
    assert w * h >= 512 * 512


def test_build_body_text_to_image_has_no_image_item():
    body = nodes_image.build_body(
        prompt="a cat", negative_prompt="", size="1024*1024", n=1,
        prompt_extend=True, prompt_extend_mode="agent", watermark=False,
        seed=0, consistent_edit=True, image_urls=[],
        force_rgba=False, enable_thinking=False,
    )
    content = body["input"]["messages"][0]["content"]
    assert content == [{"text": "a cat"}]
    assert "consistent_edit" not in body["parameters"]
    assert "seed" not in body["parameters"]


def test_build_body_reference_to_image_puts_images_first():
    body = nodes_image.build_body(
        prompt="make it night", negative_prompt="", size="1024*1024", n=1,
        prompt_extend=True, prompt_extend_mode="agent", watermark=False,
        seed=0, consistent_edit=True, image_urls=["https://x/a.png"],
        force_rgba=False, enable_thinking=False,
    )
    content = body["input"]["messages"][0]["content"]
    assert content == [{"image": "https://x/a.png"}, {"text": "make it night"}]
    assert body["parameters"]["consistent_edit"] is True


def test_build_body_sends_seed_only_when_nonzero():
    body = nodes_image.build_body(
        prompt="a cat", negative_prompt="", size="1024*1024", n=1,
        prompt_extend=True, prompt_extend_mode="agent", watermark=False,
        seed=42, consistent_edit=True, image_urls=[],
        force_rgba=False, enable_thinking=False,
    )
    assert body["parameters"]["seed"] == 42


def test_collect_references_passes_strings_through():
    slots = {"reference_image_1": "https://x/a.png", "reference_image_2": None}
    assert nodes_image.collect_references(slots) == ["https://x/a.png"]


def test_node_is_registered():
    import importlib
    import sys
    from pathlib import Path

    # The package uses relative imports, so it must be imported as a package,
    # not as a top-level __init__ module.
    parent = str(Path(__file__).resolve().parent.parent.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    package = importlib.import_module("comfyui-happywan")
    assert "HappyWan_QwenImage" in package.NODE_CLASS_MAPPINGS
    assert package.NODE_DISPLAY_NAME_MAPPINGS["HappyWan_QwenImage"] == "HappyWan Qwen Image"


def test_compute_size_never_falls_below_the_minimum_pixels():
    for aspect_ratio in nodes_image.ASPECT_RATIOS:
        for multiple in (8, 16, 32, 64, 128):
            w, h = nodes_image.compute_size(aspect_ratio, 0.25, multiple)
            assert w * h >= 512 * 512, (aspect_ratio, multiple, w, h)


def test_extract_image_urls_reads_every_content_image():
    payload = {"output": {"choices": [{"message": {"content": [
        {"image": "https://x/a.png"}, {"text": "ignored"}, {"image": "https://x/b.png"},
    ]}}]}}
    assert nodes_image.extract_image_urls(payload) == ["https://x/a.png", "https://x/b.png"]


def test_extract_image_urls_returns_empty_for_a_bare_payload():
    assert nodes_image.extract_image_urls({"output": {"choices": []}}) == []


def test_download_images_stacks_into_one_batch(monkeypatch):
    import asyncio
    import torch
    from nodes import client

    async def fake_download(url):
        return b""

    def fake_decode(data):
        return torch.zeros(1, 8, 8, 3)

    monkeypatch.setattr(client, "download_image", fake_download)
    monkeypatch.setattr(nodes_image, "_decode_image", fake_decode)
    batch = asyncio.run(nodes_image.download_images(["https://x/a.png", "https://x/b.png"]))
    assert batch.shape == (2, 8, 8, 3)


def test_build_body_omits_consistent_edit_when_force_rgba():
    body = nodes_image.build_body(
        prompt="p", negative_prompt="", size="1024*1024", n=1,
        prompt_extend=True, prompt_extend_mode="agent", watermark=False,
        seed=0, consistent_edit=True, image_urls=["https://x/a.png"],
        force_rgba=True, enable_thinking=False,
    )
    assert body["parameters"]["force_rgba"] is True
    assert "consistent_edit" not in body["parameters"]


def test_build_body_sends_enable_thinking_only_with_prompt_extend():
    body = nodes_image.build_body(
        prompt="p", negative_prompt="", size="1024*1024", n=1,
        prompt_extend=True, prompt_extend_mode="agent", watermark=False,
        seed=0, consistent_edit=True, image_urls=[],
        force_rgba=False, enable_thinking=True,
    )
    assert body["parameters"]["enable_thinking"] is True

    body2 = nodes_image.build_body(
        prompt="p", negative_prompt="", size="1024*1024", n=1,
        prompt_extend=False, prompt_extend_mode="agent", watermark=False,
        seed=0, consistent_edit=True, image_urls=[],
        force_rgba=False, enable_thinking=True,
    )
    assert "enable_thinking" not in body2["parameters"]


def test_node_schema_has_the_four_outputs():
    schema = nodes_image.HappyWanQwenImage.define_schema()
    assert [o.id for o in schema.outputs] == ["image", "task_id", "image_urls", "request_id"]


def test_execute_non_blocking_returns_the_task_id(monkeypatch):
    import asyncio
    from comfy_execution.graph_utils import ExecutionBlocker
    from nodes import client, config

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})

    async def fake_create(api_key, workspace_id, region, body):
        return "img-1"

    monkeypatch.setattr(client, "create_image_task", fake_create)
    out = asyncio.run(nodes_image.HappyWanQwenImage.execute(
        api_key_name="k", prompt="a cat", negative_prompt="", aspect_ratio="1:1",
        megapixels=2.0, multiple=32, n=1, prompt_extend=True,
        prompt_extend_mode="agent", watermark=False, seed=0, timeout=300,
        poll_interval=10.0, non_blocking=True, force_rgba=False,
        enable_thinking=False, reference_images=None, consistent_edit=True,
    ))
    assert isinstance(out.result[0], ExecutionBlocker)
    assert out.result[1] == "img-1"


def test_execute_returns_the_batch_from_a_succeeded_task(monkeypatch):
    import asyncio
    import torch
    from nodes import client, config

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})

    async def fake_create(api_key, workspace_id, region, body):
        return "img-1"

    async def fake_wait(api_key, workspace_id, region, task_id, timeout, poll_interval):
        # wait_for_task returns the task's `output` dict, not the full payload.
        return {"task_status": "SUCCEEDED", "choices": [{"message": {"content": [
            {"image": "https://x/a.png"},
        ]}}]}

    async def fake_download(url):
        return b""

    def fake_decode(data):
        return torch.zeros(1, 8, 8, 3)

    monkeypatch.setattr(client, "create_image_task", fake_create)
    monkeypatch.setattr(client, "wait_for_task", fake_wait)
    monkeypatch.setattr(client, "download_image", fake_download)
    monkeypatch.setattr(nodes_image, "_decode_image", fake_decode)

    out = asyncio.run(nodes_image.HappyWanQwenImage.execute(
        api_key_name="k", prompt="a cat", negative_prompt="", aspect_ratio="1:1",
        megapixels=2.0, multiple=32, n=1, prompt_extend=True,
        prompt_extend_mode="agent", watermark=False, seed=0, timeout=300,
        poll_interval=10.0, non_blocking=False, force_rgba=False,
        enable_thinking=False, reference_images=None, consistent_edit=True,
    ))
    assert out.result[0].shape == (1, 8, 8, 3)
    assert out.result[1] == "img-1"
    assert out.result[2] == "https://x/a.png"


def test_non_blocking_returns_a_message_for_image_urls(monkeypatch):
    import asyncio
    from comfy_execution.graph_utils import ExecutionBlocker
    from nodes import client, config

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})

    async def fake_create(api_key, workspace_id, region, body):
        return "img-1"

    monkeypatch.setattr(client, "create_image_task", fake_create)
    out = asyncio.run(nodes_image.HappyWanQwenImage.execute(
        api_key_name="k", prompt="a cat", negative_prompt="", aspect_ratio="1:1",
        megapixels=2.0, multiple=32, n=1, prompt_extend=True,
        prompt_extend_mode="agent", watermark=False, seed=0, timeout=300,
        poll_interval=10.0, non_blocking=True, force_rgba=False,
        enable_thinking=False, reference_images=None, consistent_edit=True,
    ))
    assert isinstance(out.result[0], ExecutionBlocker)
    assert out.result[1] == "img-1"
    assert isinstance(out.result[2], str)
    assert "img-1" in out.result[2]
    assert "HappyWan Qwen Query Task" in out.result[2]


def test_timeout_returns_a_message_for_image_urls(monkeypatch):
    import asyncio
    from comfy_execution.graph_utils import ExecutionBlocker
    from nodes import client, config

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})

    async def fake_create(api_key, workspace_id, region, body):
        return "img-2"

    async def fake_wait(api_key, workspace_id, region, task_id, timeout, poll_interval):
        return {"task_status": "RUNNING"}

    monkeypatch.setattr(client, "create_image_task", fake_create)
    monkeypatch.setattr(client, "wait_for_task", fake_wait)
    out = asyncio.run(nodes_image.HappyWanQwenImage.execute(
        api_key_name="k", prompt="a cat", negative_prompt="", aspect_ratio="1:1",
        megapixels=2.0, multiple=32, n=1, prompt_extend=True,
        prompt_extend_mode="agent", watermark=False, seed=0, timeout=300,
        poll_interval=10.0, non_blocking=False, force_rgba=False,
        enable_thinking=False, reference_images=None, consistent_edit=True,
    ))
    assert isinstance(out.result[0], ExecutionBlocker)
    assert out.result[1] == "img-2"
    assert isinstance(out.result[2], str)
    assert "img-2" in out.result[2]
    assert "RUNNING" in out.result[2]
