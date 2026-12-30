import pytest
from nodes import nodes_task


def test_query_task_schema():
    schema = nodes_task.HappyWanQueryTask.define_schema()
    assert schema.node_id == "HappyWan_QueryTask"
    assert schema.category == "api node/HappyWan"
    names = {i.id for i in schema.inputs}
    assert {"api_key_name", "task_id", "timeout", "poll_interval"} <= names


def test_task_list_schema_has_no_outputs():
    schema = nodes_task.HappyWanTaskList.define_schema()
    assert schema.node_id == "HappyWan_TaskList"
    assert schema.outputs == []


def test_raise_if_terminal_passes_succeeded():
    nodes_task.raise_if_terminal({"task_status": "SUCCEEDED"})


def test_raise_if_terminal_passes_running():
    nodes_task.raise_if_terminal({"task_status": "RUNNING"})


def test_raise_if_terminal_raises_on_failed():
    with pytest.raises(nodes_task.TaskTerminalError) as exc:
        nodes_task.raise_if_terminal({"task_status": "FAILED", "code": "InvalidParameter", "message": "bad"})
    assert "InvalidParameter" in str(exc.value)


def test_query_task_downloads_a_finished_task(monkeypatch):
    import asyncio
    from nodes import client, config

    async def fake_get_task(api_key, workspace_id, region, task_id):
        return {"task_status": "SUCCEEDED", "video_url": "https://x/y.mp4"}

    async def fake_download(url):
        return b"video-bytes"

    monkeypatch.setattr(client, "get_task", fake_get_task)
    monkeypatch.setattr(client, "download_video", fake_download)
    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})
    out = asyncio.run(
        nodes_task.HappyWanQueryTask.execute(
            api_key_name="A", task_id="t1", timeout=60, poll_interval=1.0
        )
    )
    assert out.args[2] == "t1"
    assert out.args[3] == "SUCCEEDED"


def test_qwen_query_task_schema():
    from nodes import nodes_task

    schema = nodes_task.HappyWanQwenQueryTask.define_schema()
    assert schema.node_id == "HappyWan_QwenQueryTask"
    assert schema.category == "api node/HappyWan"
    assert [o.id for o in schema.outputs] == ["image", "task_id", "status", "image_urls"]


def test_qwen_query_task_returns_the_image_batch(monkeypatch):
    import asyncio
    import torch
    from nodes import client, config, nodes_task, nodes_image

    monkeypatch.setattr(config, "get_credentials", lambda name: {"apiKey": "k", "workspaceId": "ws", "region": "cn-beijing"})

    async def fake_get_task(api_key, workspace_id, region, task_id):
        return {"task_status": "SUCCEEDED", "choices": [{"message": {"content": [
            {"image": "https://x/a.png"},
        ]}}]}

    async def fake_download(url):
        return b""

    def fake_decode(data):
        return torch.zeros(1, 8, 8, 3)

    monkeypatch.setattr(client, "get_task", fake_get_task)
    monkeypatch.setattr(client, "download_image", fake_download)
    monkeypatch.setattr(nodes_image, "_decode_image", fake_decode)

    out = asyncio.run(nodes_task.HappyWanQwenQueryTask.execute(
        api_key_name="k", task_id="img-1", timeout=300, poll_interval=10.0,
    ))
    assert out.result[0].shape == (1, 8, 8, 3)
    assert out.result[1] == "img-1"
    assert out.result[2] == "SUCCEEDED"
    assert out.result[3] == "https://x/a.png"
