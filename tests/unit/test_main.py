import asyncio
import logging
from unittest.mock import AsyncMock, Mock, patch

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
