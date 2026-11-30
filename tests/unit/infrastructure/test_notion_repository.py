"""
Unit Tests for NotionBetRepository with Mocked Notion API

Tests the NotionBetRepository adapter in isolation by mocking the Notion client
and verifying error handling, logging, and exception chaining.
"""

import pytest
import logging
import threading
from unittest.mock import Mock, AsyncMock, patch
from notion_client.errors import APIResponseError
from domain.entities import Bet
from domain.value_objects import Money, Odds

from infrastructure.notion.notion_bet_repository import (
    NotionBetRepository,
    NotionRepositoryError,
)


@pytest.fixture
def mock_notion_client():
    """Mock del cliente de Notion"""
    client = Mock()
    client.pages = Mock()
    client.databases = Mock()
    return client


@pytest.fixture
def repository(mock_notion_client):
    """Repository con cliente mockeado"""
    repo = NotionBetRepository(
        notion_client=mock_notion_client, database_id="mock-database-id"
    )
    return repo


class TestNotionBetRepositorySave:
    """Tests para el método save()"""

    @pytest.mark.parametrize("analysis", ["[]", "null", [], 42, None, "invalid JSON"])
    async def test_save_invalid_analysis_is_rejected_before_io(
        self, repository, mock_notion_client, analysis, caplog
    ):
        repository.tipster_database_id = "tipsters-test-db"

        with pytest.raises(ValueError):
            await repository.save({"event": "Test", "amount": 5, "odds": 2, "analyzed_data": analysis})

        assert mock_notion_client.mock_calls == []
        assert any(record.levelname == "WARNING" for record in caplog.records)

    @pytest.mark.parametrize("odds", ["NaN", "Infinity", "-Infinity"])
    async def test_save_nonfinite_odds_is_rejected(self, repository, mock_notion_client, odds):
        repository.tipster_database_id = "tipsters-test-db"

        with pytest.raises(ValueError, match="odds"):
            await repository.save({"event": "Test", "amount": 5, "odds": odds})

        assert mock_notion_client.mock_calls == []

    async def test_save_does_not_log_analysis_payload(self, repository, mock_notion_client, caplog):
        mock_notion_client.pages.create.return_value = {"id": "page-123"}
        caplog.set_level(logging.INFO)

        await repository.save({"analyzed_data": {
            "Evento": "private-event", "Mercado": "private-market",
            "Seleccion": "private-selection", "Monto_Apostado": "9876.54", "Cuota": "3.14159",
        }})

        for sensitive_value in ("private-event", "private-market", "private-selection", "9876.54", "3.14159"):
            assert sensitive_value not in caplog.text

    async def test_file_reference_preserves_enrichment(self, repository, mock_notion_client):
        mock_notion_client.pages.create.return_value = {"id": "page-123"}

        await repository.save({
            "event": "Test", "amount": 5, "odds": 2,
            "market": "Test market", "filename": "bet.jpg",
        })

        properties = mock_notion_client.pages.create.call_args.kwargs["properties"]
        market = properties["Mercado"]["rich_text"][0]["text"]["content"]
        assert "Test market" in market
        assert "Tipster: Personal" in market
        assert "bet.jpg" in market

    @pytest.mark.parametrize("data, expected", [
        ({"analyzed_data": {"Monto_Apostado": "50,50"}}, 50.5),
        ({"analyzed_data": {"Monto_Apostado": "1.234,56 EUR"}}, 1234.56),
        ({"analyzed_data": {"monto": "USD 1,234.56"}}, 1234.56),
        ({"analyzed_data": {"Monto": "25,50"}}, 25.5),
        ({"amount": 12.5}, 12.5),
    ])
    async def test_save_preserves_amount(self, repository, mock_notion_client, data, expected):
        mock_notion_client.pages.create.return_value = {"id": "page-123"}
        await repository.save({"event": "Test", "odds": 2, **data})
        properties = mock_notion_client.pages.create.call_args.kwargs["properties"]
        assert properties["Importe apostado"]["number"] == expected

    async def test_zero_amount_is_not_replaced_by_analysis(self, repository, mock_notion_client):
        repository.tipster_database_id = "tipsters-test-db"
        with pytest.raises(ValueError, match="Stake must be positive"):
            await repository.save({
                "event": "Test", "odds": 2, "amount": 0,
                "analyzed_data": {"Monto_Apostado": "99"},
            })
        assert mock_notion_client.mock_calls == []

    @pytest.mark.parametrize("date", [None, "No especificado", "2024-12-20", "31/02/2024"])
    async def test_save_preserves_event_date(self, repository, mock_notion_client, date):
        mock_notion_client.pages.create.return_value = {"id": "page-123"}
        await repository.save({
            "event": "Test", "odds": 2, "amount": 5,
            "analyzed_data": {"Fecha_Evento": date},
        })
        properties = mock_notion_client.pages.create.call_args.kwargs["properties"]
        if date == "2024-12-20":
            assert properties["Fecha"] == {"date": {"start": "2024-12-20T00:00:00"}}
        else:
            assert "Fecha" not in properties

    async def test_save_uses_entity_stake(self, repository, mock_notion_client):
        mock_notion_client.pages.create.return_value = {"id": "page-123"}
        bet = Bet.create_from_telegram(123, "user", 456)
        bet.event = "Test"
        bet.stake = Money.from_string("50,50")
        bet.odds = Odds.from_string("2")
        await repository.save(bet)
        properties = mock_notion_client.pages.create.call_args.kwargs["properties"]
        assert properties["Importe apostado"]["number"] == 50.5

    @pytest.mark.asyncio
    async def test_save_success(self, repository, mock_notion_client):
        """Test guardado exitoso de apuesta"""
        # Arrange
        mock_notion_client.pages.create.return_value = {
            "id": "page-123",
            "properties": {},
        }

        bet_data = {
            "evento": "Real Madrid vs Barcelona",
            "cuota": "2.5",
            "monto": "10.00",
        }

        # Act
        page_id = await repository.save(bet_data)

        # Assert
        assert page_id == "page-123"
        mock_notion_client.pages.create.assert_called_once()

    @pytest.mark.asyncio
    async def test_save_handles_api_response_error(
        self, repository, mock_notion_client
    ):
        """Test manejo de APIResponseError al guardar"""
        # Arrange
        api_error = APIResponseError(
            response=Mock(status=400),
            message="Invalid properties",
            code="validation_error",
        )
        mock_notion_client.pages.create.side_effect = api_error

        # Act & Assert
        with pytest.raises(NotionRepositoryError) as exc_info:
            await repository.save({"evento": "Test", "cuota": 2, "monto": 5})

        assert "Error de Notion API" in str(exc_info.value)
        assert exc_info.value.__cause__ == api_error

    @pytest.mark.asyncio
    async def test_save_handles_generic_exception(self, repository, mock_notion_client):
        """Test manejo de excepciones genéricas"""
        # Arrange
        mock_notion_client.pages.create.side_effect = Exception("Network timeout")

        # Act & Assert
        with pytest.raises(NotionRepositoryError) as exc_info:
            await repository.save({"evento": "Test", "cuota": 2, "monto": 5})

        assert "Error guardando apuesta" in str(exc_info.value)
        assert isinstance(exc_info.value.__cause__, Exception)


class TestNotionBetRepositoryFindById:
    """Tests para el método find_by_id()"""

    @pytest.mark.asyncio
    async def test_find_by_id_success(self, repository, mock_notion_client):
        """Test búsqueda exitosa de apuesta"""
        # Arrange
        mock_notion_client.pages.retrieve.return_value = {
            "id": "page-123",
            "properties": {
                "Evento / Selección": {"title": [{"text": {"content": "Test Event"}}]},
                "Fecha": {"date": {"start": "2024-12-20"}},
                "Tipster": {"relation": [{"id": "tipster-123"}]},
            },
        }

        # Act
        result = await repository.find_by_id("page-123")

        # Assert
        assert result is not None
        assert result["id"] == "page-123"
        assert result["event"] == "Test Event"
        assert result["event_date"] == "2024-12-20"
        assert result["tipster_ids"] == ["tipster-123"]
        mock_notion_client.pages.retrieve.assert_called_once_with("page-123")

    @pytest.mark.asyncio
    async def test_find_by_id_not_found(self, repository, mock_notion_client):
        """Test búsqueda de apuesta no existente"""
        # Arrange
        api_error = APIResponseError(
            response=Mock(status=404), message="Page not found", code="object_not_found"
        )
        mock_notion_client.pages.retrieve.side_effect = api_error

        # Act
        result = await repository.find_by_id("nonexistent-id")

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_find_by_id_handles_api_error(self, repository, mock_notion_client):
        """Test manejo de otros errores de API"""
        # Arrange
        api_error = APIResponseError(
            response=Mock(status=500),
            message="Internal server error",
            code="internal_error",
        )
        mock_notion_client.pages.retrieve.side_effect = api_error

        # Act & Assert
        with pytest.raises(NotionRepositoryError) as exc_info:
            await repository.find_by_id("page-123")

        assert "Error buscando apuesta" in str(exc_info.value)


class TestNotionBetRepositoryUpdateStatus:
    """Tests para el método update_status()"""

    @pytest.mark.asyncio
    async def test_update_status_success(self, repository, mock_notion_client):
        """Test actualización exitosa de estado"""
        # Arrange
        mock_notion_client.pages.update.return_value = {
            "id": "page-123",
            "properties": {},
        }

        # Act
        result = await repository.update_status("page-123", "Ganada")

        # Assert
        assert result is True
        mock_notion_client.pages.update.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_status_handles_api_error(
        self, repository, mock_notion_client
    ):
        """Test manejo de error al actualizar estado"""
        # Arrange
        api_error = APIResponseError(
            response=Mock(status=400), message="Invalid status", code="validation_error"
        )
        mock_notion_client.pages.update.side_effect = api_error

        # Act & Assert
        with pytest.raises(NotionRepositoryError) as exc_info:
            await repository.update_status("page-123", "Ganada")

        assert "Error actualizando estado" in str(exc_info.value)
        assert exc_info.value.__cause__ == api_error

    async def test_invalid_status_is_rejected_before_io(self, repository, mock_notion_client):
        with pytest.raises(ValueError):
            await repository.update_status("page-123", "InvalidStatus")
        mock_notion_client.pages.update.assert_not_called()


class TestNotionBetRepositoryFindAll:
    """Tests para el método find_all()"""

    async def test_find_all_paginates_with_offset_and_filter(self, repository, mock_notion_client):
        pages = [{"id": f"page-{i}", "properties": {}} for i in range(204)]
        mock_notion_client.databases.query.side_effect = [
            {"results": pages[:100], "has_more": True, "next_cursor": "cursor-1"},
            {"results": pages[100:200], "has_more": True, "next_cursor": "cursor-2"},
            {"results": pages[200:], "has_more": False},
        ]

        results = await repository.find_all(limit=105, offset=99, status="Pendiente")

        assert [bet["id"] for bet in results] == [f"page-{i}" for i in range(99, 204)]
        calls = mock_notion_client.databases.query.call_args_list
        assert len(calls) == 3
        assert [call.kwargs["page_size"] for call in calls] == [100, 100, 4]
        assert [call.kwargs.get("start_cursor") for call in calls] == [None, "cursor-1", "cursor-2"]
        assert all(call.kwargs["filter"] == {
            "property": "Resultado", "select": {"equals": "Pendiente"}
        } for call in calls)

    async def test_offset_beyond_results_returns_empty(self, repository, mock_notion_client):
        mock_notion_client.databases.query.return_value = {
            "results": [{"id": "page-1", "properties": {}}], "has_more": False,
        }
        assert await repository.find_all(limit=2, offset=5) == []

    async def test_query_failure_is_not_an_empty_result(self, repository, mock_notion_client):
        error = RuntimeError("unavailable")
        mock_notion_client.databases.query.side_effect = error
        with pytest.raises(NotionRepositoryError) as exc_info:
            await repository.find_all()
        assert exc_info.value.__cause__ is error

    @pytest.mark.parametrize("limit, offset", [(0, 0), (-1, 0), (1, -1)])
    async def test_invalid_pagination_is_rejected(self, repository, mock_notion_client, limit, offset):
        with pytest.raises(ValueError):
            await repository.find_all(limit=limit, offset=offset)
        mock_notion_client.databases.query.assert_not_called()

    async def test_missing_cursor_is_reported(self, repository, mock_notion_client):
        mock_notion_client.databases.query.return_value = {"results": [], "has_more": True}
        with pytest.raises(NotionRepositoryError):
            await repository.find_all()

    async def test_repeated_cursor_stops_pagination(self, repository, mock_notion_client):
        mock_notion_client.databases.query.side_effect = [
            {"results": [], "has_more": True, "next_cursor": "same-cursor"},
            {"results": [], "has_more": True, "next_cursor": "same-cursor"},
        ]
        with pytest.raises(NotionRepositoryError):
            await repository.find_all()
        assert mock_notion_client.databases.query.call_count == 2

    @pytest.mark.asyncio
    async def test_find_all_success(self, repository, mock_notion_client):
        """Test listado exitoso de apuestas"""
        # Arrange
        mock_notion_client.databases.query.return_value = {
            "results": [
                {"id": "page-1", "properties": {}},
                {"id": "page-2", "properties": {}},
            ]
        }

        # Act
        results = await repository.find_all(limit=10)

        # Assert
        assert len(results) == 2
        assert results[0]["id"] == "page-1"

    @pytest.mark.asyncio
    async def test_find_all_with_status_filter(self, repository, mock_notion_client):
        """Test filtrado por estado"""
        # Arrange
        mock_notion_client.databases.query.return_value = {
            "results": [{"id": "page-1", "properties": {}}]
        }

        # Act
        results = await repository.find_all(status="Pendiente")

        # Assert
        call_args = mock_notion_client.databases.query.call_args
        assert call_args is not None
        assert "filter" in call_args[1]


async def test_notion_io_runs_off_event_loop(repository, mock_notion_client):
    loop_thread = threading.get_ident()
    threads = []

    def response(**kwargs):
        threads.append(threading.get_ident())
        return {"id": "page-123", "properties": {"Name": {"type": "title"}}, "results": []}

    repository.tipster_database_id = "tipsters-test-db"
    mock_notion_client.pages.create.side_effect = response
    mock_notion_client.pages.update.side_effect = response
    mock_notion_client.databases.retrieve.side_effect = response
    mock_notion_client.databases.query.side_effect = response
    mock_notion_client.pages.retrieve.side_effect = lambda page_id: response()

    await repository.save({"event": "Test", "amount": 1, "odds": 2})
    await repository.find_by_id("page-123")
    await repository.update_status("page-123", "Ganada")
    await repository.find_all()

    assert len(threads) == 7
    assert all(thread != loop_thread for thread in threads)
