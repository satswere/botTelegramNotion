import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from main import BotApplication, setup_logging


@pytest.fixture
def app():
    instance = BotApplication.__new__(BotApplication)
    instance.logger = logging.getLogger("test.bot")
    instance.processing_queue = asyncio.Queue()
    instance.queue_task = None
    instance.handlers = {name: Mock() for name in ("start", "help", "status", "image")}
    instance.handlers["image"].process_from_queue = AsyncMock()
    instance.config = {"telegram_token": "synthetic-token"}
    return instance


@pytest.fixture
def openai_request():
    with patch("main.aiohttp.ClientSession") as client_session:
        session = MagicMock()
        response = Mock(status=200)
        client_session.return_value.__aenter__.return_value = session
        session.post.return_value.__aenter__.return_value = response
        yield session.post, response


async def test_openai_check_uses_configured_responses_deployment(openai_request):
    post, _ = openai_request
    url = "https://example.services.ai.azure.com/openai/v1/responses"

    await BotApplication._check_openai(url, "synthetic-key", "custom-mini-deployment")

    post.assert_called_once()
    assert post.call_args.args == (url,)
    assert post.call_args.kwargs["headers"]["api-key"] == "synthetic-key"
    payload = post.call_args.kwargs["json"]
    assert payload["model"] == "custom-mini-deployment"
    assert "input" in payload
    assert "messages" not in payload


async def test_openai_check_uses_chat_completions_strategy(openai_request):
    post, _ = openai_request
    url = "https://example.openai.azure.com/openai/deployments/custom/chat/completions"

    await BotApplication._check_openai(url, "synthetic-key", "2024-10-21")

    assert post.call_args.args == (f"{url}?api-version=2024-10-21",)
    payload = post.call_args.kwargs["json"]
    assert "messages" in payload
    assert "input" not in payload
    assert "model" not in payload


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
async def test_openai_check_rejects_http_errors(openai_request, status):
    _, response = openai_request
    response.status = status

    with pytest.raises(ConnectionError, match=str(status)) as error:
        await BotApplication._check_openai(
            "https://example.services.ai.azure.com/openai/v1/responses",
            "synthetic-key",
            "custom-mini-deployment",
        )

    if status == 404:
        assert "despliegue" in str(error.value)


def test_startup_passes_configured_model_to_openai_check(app, monkeypatch):
    url = "https://example.services.ai.azure.com/openai/v1/responses"
    monkeypatch.setenv("OPENAI_API_URL", url)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    monkeypatch.setenv("API_VERSION", "custom-mini-deployment")
    app.config["database_id"] = "synthetic-database"
    app.infrastructure = {"notion_client": Mock()}
    app._check_openai = AsyncMock()

    with patch("main.Bot") as bot:
        bot.return_value.get_me = AsyncMock(return_value=Mock(username="synthetic-bot"))
        app._validate_connections()

    app._check_openai.assert_awaited_once_with(
        url, "synthetic-key", "custom-mini-deployment"
    )


@pytest.mark.parametrize("error", [None, RuntimeError("synthetic failure")])
async def test_queue_acknowledges_work_and_stop_signal(app, error, caplog):
    handler = app.handlers["image"].process_from_queue
    handler.side_effect = error
    await app.processing_queue.put(("update", "context"))
    await app.processing_queue.put(None)

    with patch("main.asyncio.sleep", new_callable=AsyncMock):
        await asyncio.wait_for(app._process_queue(), timeout=1)
    await asyncio.wait_for(app.processing_queue.join(), timeout=0.1)

    handler.assert_awaited_once_with("update", "context")
    assert "synthetic failure" not in caplog.text


async def test_queue_acknowledges_each_item_once_after_delay_failure(app):
    await app.processing_queue.put(("first", "context"))
    await app.processing_queue.put(("second", "context"))
    await app.processing_queue.put(None)

    with patch("main.asyncio.sleep", new_callable=AsyncMock) as sleep:
        sleep.side_effect = RuntimeError("synthetic delay failure")
        await asyncio.wait_for(app._process_queue(), timeout=1)
    await asyncio.wait_for(app.processing_queue.join(), timeout=0.1)

    assert app.handlers["image"].process_from_queue.await_count == 2


async def test_queue_acknowledges_cancelled_inflight_item(app):
    entered = asyncio.Event()

    async def wait_for_cancellation(*args):
        entered.set()
        await asyncio.Event().wait()

    app.handlers["image"].process_from_queue.side_effect = wait_for_cancellation
    await app.processing_queue.put(("update", "context"))
    task = asyncio.create_task(app._process_queue())
    try:
        await asyncio.wait_for(entered.wait(), timeout=1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    await asyncio.wait_for(app.processing_queue.join(), timeout=0.1)


async def test_shutdown_drains_queue_and_is_idempotent(app):
    await app.processing_queue.put(("update", "context"))
    with patch("main.asyncio.sleep", new_callable=AsyncMock):
        await app._on_startup(Mock())
        await asyncio.wait_for(app._on_shutdown(Mock()), timeout=1)
        await asyncio.wait_for(app._on_shutdown(Mock()), timeout=1)

    await asyncio.wait_for(app.processing_queue.join(), timeout=0.1)
    assert app.queue_task is None
    app.handlers["image"].process_from_queue.assert_awaited_once()


def test_queue_shutdown_precedes_telegram_shutdown(app):
    builder = Mock()
    for method in ("token", "post_init", "post_stop", "post_shutdown"):
        getattr(builder, method).return_value = builder

    with patch("main.Application.builder", return_value=builder):
        app.run()

    builder.post_stop.assert_called_once_with(app._on_shutdown)
    builder.post_shutdown.assert_called_once_with(app._on_shutdown)
    builder.build.return_value.run_polling.assert_called_once_with(allowed_updates=["message"])


def test_logging_does_not_emit_http_request_urls(caplog):
    caplog.set_level(logging.INFO)
    http_logger = logging.getLogger("httpx")
    core_logger = logging.getLogger("httpcore")
    levels = (http_logger.level, core_logger.level)
    try:
        with patch("main.logging.FileHandler"), patch("main.logging.basicConfig"):
            setup_logging()
        http_logger.info("HTTP Request: https://api.telegram.org/botsynthetic-secret/getMe")
        http_logger.warning("Synthetic transport warning")
        assert "synthetic-secret" not in caplog.text
        assert "Synthetic transport warning" in caplog.text
    finally:
        http_logger.setLevel(levels[0])
        core_logger.setLevel(levels[1])
