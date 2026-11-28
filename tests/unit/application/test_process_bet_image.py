"""Regression tests for the image-to-bet workflow without external services."""

from unittest.mock import AsyncMock

import pytest

from application.dtos import ImageDTO, MessageDTO
from application.use_cases.process_bet_image import ProcessBetImageUseCase


@pytest.fixture
def workflow():
    analyzer = AsyncMock()
    storage = AsyncMock()
    storage.delete.return_value = True
    repository = AsyncMock()
    repository.save.return_value = "bet-123"
    use_case = ProcessBetImageUseCase(analyzer, storage, repository)
    image = ImageDTO(filename="bet.jpg", file_path=r"C:\temp\bet.jpg")
    message = MessageDTO(123, 456, 789, "test-user", "Test User")
    return use_case, analyzer, storage, repository, image, message


@pytest.mark.parametrize("response", ['[]', 'null', '42', '"Evento"', 'invalid JSON'])
async def test_invalid_analysis_preserves_fallback_and_cleans_up(workflow, response, caplog):
    use_case, analyzer, storage, repository, image, message = workflow
    analyzer.analyze_image.return_value = response

    result = await use_case.execute(image, message, "file-123")

    saved_bet = repository.save.call_args.args[0]
    assert saved_bet.raw_analysis["raw_analysis"] == response
    assert saved_bet.raw_analysis["Estado_Apuesta"] == "Pendiente"
    assert result.id == "bet-123"
    assert result.has_images
    storage.delete.assert_awaited_once_with("bet.jpg")
    assert any(record.levelname == "WARNING" for record in caplog.records)


async def test_valid_analysis_flows_to_entity_and_cleans_up(workflow):
    use_case, analyzer, storage, repository, image, message = workflow
    analyzer.analyze_image.return_value = (
        '```json\n{"Evento": "Test Event", "Monto_Apostado": "50,50", '
        '"Cuota": "1.80", "Mercado": null}\n```'
    )

    result = await use_case.execute(image, message, "file-123")

    assert result.event == "Test Event"
    assert result.stake_amount == 50.5
    assert result.odds_value == 1.8
    assert repository.save.call_args.args[0].raw_analysis["Mercado"] is None
    storage.delete.assert_awaited_once_with("bet.jpg")


@pytest.mark.parametrize("failing_service", ["analysis", "repository"])
async def test_failure_still_cleans_up(workflow, failing_service):
    use_case, analyzer, storage, repository, image, message = workflow
    analyzer.analyze_image.return_value = '{}'
    error = RuntimeError("service unavailable")
    if failing_service == "analysis":
        analyzer.analyze_image.side_effect = error
    else:
        repository.save.side_effect = error

    with pytest.raises(RuntimeError) as exc_info:
        await use_case.execute(image, message, "file-123")

    assert exc_info.value is error
    storage.delete.assert_awaited_once_with("bet.jpg")


@pytest.mark.parametrize("cleanup_result", [False, OSError("private-path")])
async def test_cleanup_failure_is_logged_without_hiding_success(workflow, cleanup_result, caplog):
    use_case, analyzer, storage, repository, image, message = workflow
    analyzer.analyze_image.return_value = '{}'
    if isinstance(cleanup_result, Exception):
        storage.delete.side_effect = cleanup_result
    else:
        storage.delete.return_value = cleanup_result

    result = await use_case.execute(image, message, "file-123")

    assert result.id == "bet-123"
    assert any(record.levelname == "WARNING" for record in caplog.records)
    assert "private-path" not in caplog.text
