import asyncio
import threading
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from presentation.handlers.status_handler import StatusHandler


@pytest.fixture
def handler():
    return StatusHandler(Mock(), Mock(), "test-db", Path("unused"), asyncio.Queue())


async def test_status_connection_check_runs_off_event_loop(handler):
    loop_thread = threading.get_ident()
    threads = []
    handler._notion_client.databases.retrieve.side_effect = (
        lambda database_id: threads.append(threading.get_ident())
    )

    result = await handler._check_notion_connection()

    assert "Conectado" in result
    assert len(threads) == 1
    assert threads[0] != loop_thread


async def test_status_connection_error_is_safe_and_logged(handler, caplog):
    handler._notion_client.databases.retrieve.side_effect = RuntimeError("private-token")

    result = await handler._check_notion_connection()

    assert "Error" in result
    assert "private-token" not in result + caplog.text
    assert any(record.levelname == "WARNING" for record in caplog.records)


async def test_status_command_failure_is_safe_and_reported(handler, caplog):
    handler._orchestrator.execute_status_command = AsyncMock(
        side_effect=RuntimeError("private-token")
    )
    update = Mock()
    update.message.reply_text = AsyncMock()

    await handler.handle(update, Mock())

    update.message.reply_text.assert_awaited_once()
    response = update.message.reply_text.call_args.args[0]
    assert "Error" in response
    assert "private-token" not in response + caplog.text
    assert any(record.levelname == "ERROR" for record in caplog.records)
