"""Test de integración para NotionBetRepository"""

import pytest
import os
from unittest.mock import patch
from notion_client import Client
from infrastructure.notion import NotionBetRepository


@pytest.fixture
def notion_repository():
    """Solo escribe en una base de pruebas con autorizacion explicita."""
    if os.getenv("RUN_NOTION_INTEGRATION") != "1":
        pytest.skip("Integracion desactivada: requiere RUN_NOTION_INTEGRATION=1")

    notion_token = os.getenv("NOTION_TEST_TOKEN")
    database_id = os.getenv("NOTION_TEST_DATABASE_ID")

    if not notion_token or not database_id:
        pytest.skip("Faltan NOTION_TEST_TOKEN y/o NOTION_TEST_DATABASE_ID")

    production_id = os.getenv("NOTION_DATABASE_ID", "")
    if database_id.replace("-", "").lower() == production_id.replace("-", "").lower():
        pytest.fail("La base de pruebas debe ser distinta de NOTION_DATABASE_ID")

    with Client(auth=notion_token) as notion_client:
        yield NotionBetRepository(notion_client, database_id)


@pytest.mark.unit
@pytest.mark.parametrize("test_id", [
    "abcdef12-3456-7890-abcd-ef1234567890",
    "ABCDEF1234567890ABCDEF1234567890",
])
def test_rejects_production_database(monkeypatch, test_id):
    monkeypatch.setenv("RUN_NOTION_INTEGRATION", "1")
    monkeypatch.setenv("NOTION_TEST_TOKEN", "synthetic-token")
    monkeypatch.setenv("NOTION_TEST_DATABASE_ID", test_id)
    monkeypatch.setenv("NOTION_DATABASE_ID", "abcdef12-3456-7890-abcd-ef1234567890")
    with patch(f"{__name__}.Client") as client:
        with pytest.raises(pytest.fail.Exception, match="distinta"):
            next(notion_repository.__wrapped__())
        client.assert_not_called()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_save_bet_to_notion(notion_repository):
    """Test: Guardar una apuesta real en Notion"""

    bet_data = {
        "event": "Test - Barcelona vs Real Madrid",
        "market": "Ganador del partido",
        "selection": "Barcelona",
        "odds": 1.80,
        "amount": 50.0,
        "status": "Pendiente",
    }

    # Guardar apuesta
    bet_id = await notion_repository.save(bet_data)

    assert bet_id is not None
    assert isinstance(bet_id, str)
    assert len(bet_id) > 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_find_bet_by_id(notion_repository):
    """Test: Buscar una apuesta por ID"""

    # Primero guardar una apuesta
    bet_data = {"event": "Test - Find by ID", "odds": 2.0, "amount": 100.0}

    bet_id = await notion_repository.save(bet_data)

    # Luego buscarla
    found_bet = await notion_repository.find_by_id(bet_id)

    assert found_bet is not None
    assert found_bet["id"] == bet_id
    assert "Test - Find by ID" in found_bet["event"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_update_bet_status(notion_repository):
    """Test: Actualizar el estado de una apuesta"""

    # Crear apuesta
    bet_data = {"event": "Test - Update Status", "odds": 1.5, "amount": 10.0}
    bet_id = await notion_repository.save(bet_data)

    # Actualizar estado
    updated = await notion_repository.update_status(bet_id, "Ganada")

    assert updated is True

    # Verificar actualización
    found_bet = await notion_repository.find_by_id(bet_id)
    assert found_bet["status"] == "Ganada"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "integration"])
