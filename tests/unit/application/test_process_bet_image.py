"""Regression tests for the image-to-bet workflow without external services."""

import json
from unittest.mock import AsyncMock, Mock

import pytest

from application.dtos import ImageDTO, MessageDTO
from application.use_cases.process_bet_image import ProcessBetImageUseCase
from infrastructure.notion.notion_bet_repository import NotionBetRepository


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
async def test_invalid_analysis_is_rejected_and_cleans_up(workflow, response, caplog):
    use_case, analyzer, storage, repository, image, message = workflow
    analyzer.analyze_image.return_value = response

    with pytest.raises(ValueError, match="JSON object"):
        await use_case.execute(image, message, "file-123")

    repository.save.assert_not_awaited()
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
    analyzer.analyze_image.return_value = '{"Evento": "Test", "Cuota": "2", "Monto_Apostado": "10"}'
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
    analyzer.analyze_image.return_value = '{"Evento": "Test", "Cuota": "2", "Monto_Apostado": "10"}'
    if isinstance(cleanup_result, Exception):
        storage.delete.side_effect = cleanup_result
    else:
        storage.delete.return_value = cleanup_result

    result = await use_case.execute(image, message, "file-123")

    assert result.id == "bet-123"
    assert any(record.levelname == "WARNING" for record in caplog.records)
    assert "private-path" not in caplog.text


@pytest.mark.parametrize("status", ["Pendiente", "Ganada", "Perdida", "Anulada", "Cashout"])
async def test_image_to_notion_preserves_ticket_data(workflow, status):
    _, analyzer, storage, _, image, message = workflow
    client = Mock()
    client.pages.create.return_value = {"id": "bet-123"}
    client.databases.retrieve.return_value = {"properties": {"Nombre": {"type": "title"}}}
    client.databases.query.return_value = {"results": [{"id": "tipster-123"}]}
    repository = NotionBetRepository(client, "bets-test-db", "tipsters-test-db")
    use_case = ProcessBetImageUseCase(analyzer, storage, repository)
    message.forward_metadata = {
        "is_forwarded": True,
        "unique_identifier": "USER_999",
        "origin_info": {"origin_sender_name": "Test Tipster"},
    }
    analyzer.analyze_image.return_value = json.dumps({
        "Evento": "Test event", "Cuota": "1.80", "Monto_Apostado": "USD 50",
        "Ganancia_Potencial": "90", "Estado_Apuesta": status, "Fecha_Evento": "20/12/2024",
        "Deporte": "Baloncesto", "Liga": "NBA",
        "Fecha_Creacion_Ticket": "19/dic (18:39)",
    })

    result = await use_case.execute(image, message, "file-123")

    assert result.id == "bet-123"
    assert result.is_forwarded
    assert result.stake_currency == "USD"
    assert result.potential_profit_amount == 40
    assert result.stake_amount + result.potential_profit_amount == 90
    properties = client.pages.create.call_args.kwargs["properties"]
    assert properties["Importe apostado"]["number"] == 50
    assert properties["Cuota"]["number"] == 1.8
    assert properties["Resultado"]["select"]["name"] == status
    assert properties["Fecha"]["date"]["start"] == "2024-12-20T00:00:00"
    assert properties["Deporte"] == {"select": {"name": "Basketball"}}
    assert properties["Liga / Competición"] == {"select": {"name": "NBA"}}
    market = "".join(part["text"]["content"] for part in properties["Mercado"]["rich_text"])
    assert "Creación del ticket: 19/dic (18:39)" in market
    assert "Created time" not in properties
    assert properties["Tipster"] == {"relation": [{"id": "tipster-123"}]}
    assert client.databases.query.call_args.kwargs["filter"] == {
        "property": "Nombre", "title": {"equals": "Test Tipster"},
    }
    assert properties["Captura / Comprobante"]["files"][0]["file_upload"]["id"] == "file-123"
    storage.delete.assert_awaited_once_with("bet.jpg")


@pytest.mark.parametrize("overrides, warning_field, expected_date", [
    ({"Fecha_Evento": "private-date"}, "Fecha_Evento", None),
    ({"Ganancia_Potencial": "25"}, "Ganancia_Potencial", "2024-12-20T00:00:00"),
])
async def test_image_to_notion_recovers_optional_analysis_fields(
    workflow, overrides, warning_field, expected_date, caplog
):
    _, analyzer, storage, _, image, message = workflow
    client = Mock()
    client.pages.create.return_value = {"id": "bet-123"}
    client.databases.retrieve.return_value = {"properties": {"Nombre": {"type": "title"}}}
    client.databases.query.return_value = {"results": [{"id": "tipster-123"}]}
    repository = NotionBetRepository(client, "bets-test-db", "tipsters-test-db")
    use_case = ProcessBetImageUseCase(analyzer, storage, repository)
    analyzer.analyze_image.return_value = json.dumps({
        "Evento": "private-event", "Cuota": "2", "Monto_Apostado": "USD 10",
        "Ganancia_Potencial": "20", "Fecha_Evento": "2024-12-20", **overrides,
    })

    result = await use_case.execute(image, message, "file-123")

    assert result.id == "bet-123"
    assert result.potential_profit_amount == 10
    assert result.potential_profit_currency == "USD"
    client.pages.create.assert_called_once()
    properties = client.pages.create.call_args.kwargs["properties"]
    assert properties["Importe apostado"]["number"] == 10
    assert properties["Cuota"]["number"] == 2
    if expected_date is None:
        assert "Fecha" not in properties
    else:
        assert properties["Fecha"]["date"]["start"] == expected_date
    storage.delete.assert_awaited_once_with("bet.jpg")
    assert any(
        record.levelname == "WARNING" and warning_field in record.message
        for record in caplog.records
    )
    assert "private-event" not in caplog.text
    assert "private-date" not in caplog.text
