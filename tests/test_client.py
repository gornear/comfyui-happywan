import pytest
from nodes import client


def test_base_url_uses_workspace_and_region():
    assert client.base_url("ws", "cn-beijing") == "https://ws.cn-beijing.maas.aliyuncs.com"


def test_base_url_other_region():
    assert client.base_url("ws", "us-east-1") == "https://ws.us-east-1.maas.aliyuncs.com"


def test_error_from_response_reads_output_code_and_message():
    payload = {"output": {"code": "InvalidParameter", "message": "bad media"}}
    err = client.HappyWanError.from_response(400, payload)
    assert err.code == "InvalidParameter"
    assert "bad media" in err.message


def test_error_from_response_falls_back_to_http_status():
    err = client.HappyWanError.from_response(500, {"message": "boom"})
    assert err.code == "HTTP500"


def test_terminal_statuses():
    assert client.TERMINAL_STATUSES == {"SUCCEEDED", "FAILED", "CANCELED", "UNKNOWN"}


def test_wait_for_task_retries_network_errors(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    calls = {"n": 0}

    async def fake_get_task(api_key, workspace_id, region, task_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise client.HappyWanError("NetworkError", "connect timeout")
        return {"task_status": "SUCCEEDED", "video_url": "https://x/y.mp4"}

    monkeypatch.setattr(client, "get_task", fake_get_task)
    task = asyncio.run(
        client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=60, poll_interval=0.01)
    )
    assert task["task_status"] == "SUCCEEDED"
    assert calls["n"] == 2


def test_wait_for_task_gives_up_after_repeated_network_errors(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    async def fake_get_task(api_key, workspace_id, region, task_id):
        raise client.HappyWanError("NetworkError", "connect timeout")

    monkeypatch.setattr(client, "get_task", fake_get_task)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(
            client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=60, poll_interval=0.01)
        )
    assert exc.value.code == "NetworkError"


def test_wait_for_task_does_not_retry_business_errors(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    calls = {"n": 0}

    async def fake_get_task(api_key, workspace_id, region, task_id):
        calls["n"] += 1
        return {"task_status": "FAILED", "code": "InvalidParameter", "message": "bad"}

    monkeypatch.setattr(client, "get_task", fake_get_task)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(
            client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=60, poll_interval=0.01)
        )
    assert exc.value.code == "InvalidParameter"
    assert calls["n"] == 1


def test_wait_for_task_returns_running_task_on_timeout(monkeypatch):
    import asyncio
    import comfy.model_management

    monkeypatch.setattr(comfy.model_management, "throw_exception_if_processing_interrupted", lambda: None)

    async def fake_get_task(api_key, workspace_id, region, task_id):
        return {"task_status": "RUNNING"}

    monkeypatch.setattr(client, "get_task", fake_get_task)
    task = asyncio.run(
        client.wait_for_task("k", "ws", "cn-beijing", "t1", timeout=0.02, poll_interval=0.01)
    )
    assert task["task_status"] == "RUNNING"


def test_create_task_sends_async_header(monkeypatch):
    import asyncio
    import httpx

    captured = {}

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"task_id": "t1"}}'
        def json(self):
            return {"output": {"task_id": "t1"}}

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        async def request(self, method, url, headers=None, **kw):
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    task_id = asyncio.run(client.create_task("k", "ws", "cn-beijing", {"model": "happywan-prime"}))
    assert task_id == "t1"
    assert captured["headers"]["X-DashScope-Async"] == "enable"


def test_music_create_path_is_the_music_synthesis_endpoint():
    assert client.MUSIC_CREATE_PATH == "/api/v1/services/aigc/music-generation/music-synthesis"


def test_create_music_task_posts_to_the_music_path_with_async_header(monkeypatch):
    import asyncio
    import httpx

    captured = {}

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"task_id": "t1"}}'

        def json(self):
            return {"output": {"task_id": "t1"}}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            captured["url"] = url
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    task_id = asyncio.run(
        client.create_music_task("k", "ws", "cn-beijing", {"model": "happyshrimp-2.0"})
    )
    assert task_id == "t1"
    assert captured["url"].endswith(client.MUSIC_CREATE_PATH)
    assert captured["headers"]["X-DashScope-Async"] == "enable"


def test_create_music_task_retries_a_transient_network_error(monkeypatch):
    import asyncio
    import httpx

    calls = {"n": 0}

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"task_id": "t1"}}'

        def json(self):
            return {"output": {"task_id": "t1"}}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ConnectTimeout("connect timed out")
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    monkeypatch.setattr(client, "CREATE_RETRY_DELAY", 0.01)
    task_id = asyncio.run(
        client.create_music_task("k", "ws", "cn-beijing", {"model": "happyshrimp-2.0"})
    )
    assert task_id == "t1"
    assert calls["n"] == 2


def test_create_music_task_gives_up_after_repeated_network_errors(monkeypatch):
    import asyncio
    import httpx

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            raise httpx.ConnectTimeout("connect timed out")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    monkeypatch.setattr(client, "CREATE_RETRY_DELAY", 0.01)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(
            client.create_music_task("k", "ws", "cn-beijing", {"model": "happyshrimp-2.0"})
        )
    assert exc.value.code == "NetworkError"


def test_chat_completions_retries_a_transient_network_error(monkeypatch):
    import asyncio
    import httpx

    calls = {"n": 0}

    class FakeResponse:
        status_code = 200
        content = b'{"choices": [{"message": {"content": "hello"}}]}'

        def json(self):
            return {"choices": [{"message": {"content": "hello"}}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ConnectTimeout("connect timed out")
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    monkeypatch.setattr(client, "CREATE_RETRY_DELAY", 0.01)
    text = asyncio.run(
        client.chat_completions("k", "ws", "cn-beijing", {"model": "m"}, 60)
    )
    assert text == "hello"
    assert calls["n"] == 2


def test_chat_completions_gives_up_after_repeated_network_errors(monkeypatch):
    import asyncio
    import httpx

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            raise httpx.ConnectTimeout("connect timed out")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    monkeypatch.setattr(client, "CREATE_RETRY_DELAY", 0.01)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(client.chat_completions("k", "ws", "cn-beijing", {"model": "m"}, 60))
    assert exc.value.code == "NetworkError"


def test_get_task_retries_a_transient_network_error(monkeypatch):
    import asyncio
    import httpx

    calls = {"n": 0}

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"task_status": "RUNNING"}}'

        def json(self):
            return {"output": {"task_status": "RUNNING"}}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ConnectTimeout("connect timed out")
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    monkeypatch.setattr(client, "CREATE_RETRY_DELAY", 0.01)
    task = asyncio.run(client.get_task("k", "ws", "cn-beijing", "t1"))
    assert task["task_status"] == "RUNNING"
    assert calls["n"] == 2


def test_create_retry_keeps_the_async_header(monkeypatch):
    # The X-DashScope-Async header is mandatory; a retry that dropped it would
    # be rejected by the API.
    import asyncio
    import httpx

    seen = []

    class FakeResponse:
        status_code = 200
        content = b'{"output": {"task_id": "t1"}}'

        def json(self):
            return {"output": {"task_id": "t1"}}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def request(self, method, url, headers=None, **kw):
            seen.append(headers)
            if len(seen) == 1:
                raise httpx.ConnectTimeout("connect timed out")
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: FakeClient())
    monkeypatch.setattr(client, "CREATE_RETRY_DELAY", 0.01)
    asyncio.run(client.create_music_task("k", "ws", "cn-beijing", {"model": "happyshrimp-2.0"}))
    assert len(seen) == 2
    assert seen[0]["X-DashScope-Async"] == "enable"
    assert seen[1]["X-DashScope-Async"] == "enable"


def test_create_image_task_posts_async_to_the_image_path(monkeypatch):
    import asyncio

    captured = {}

    async def fake_send(method, url, api_key, timeout=None, **kwargs):
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")

        class FakeResponse:
            status_code = 200
            content = b"{}"

            def json(self):
                return {"output": {"task_id": "img-1", "task_status": "PENDING"}}

        return FakeResponse()

    monkeypatch.setattr(client, "_send", fake_send)
    task_id = asyncio.run(
        client.create_image_task("key", "ws", "cn-beijing", {"model": "qwen-image-3.5"})
    )
    assert captured["method"] == "POST"
    assert captured["url"] == "https://ws.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/image-generation/generation"
    assert captured["headers"] == {"X-DashScope-Async": "enable"}
    assert task_id == "img-1"


def test_create_image_task_raises_without_a_task_id(monkeypatch):
    import asyncio
    import pytest

    async def fake_send(method, url, api_key, timeout=None, **kwargs):
        class FakeResponse:
            status_code = 200
            content = b"{}"

            def json(self):
                return {"output": {}}

        return FakeResponse()

    monkeypatch.setattr(client, "_send", fake_send)
    with pytest.raises(client.HappyWanError) as exc:
        asyncio.run(client.create_image_task("key", "ws", "cn-beijing", {}))
    assert "task_id" in str(exc.value)
