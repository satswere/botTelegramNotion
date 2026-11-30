"""
Unit Tests for UpdateBetStatusUseCase
"""

import pytest
from unittest.mock import AsyncMock

from application.use_cases import UpdateBetStatusUseCase


class TestUpdateBetStatusUseCase:

    @pytest.fixture
    def mock_repository(self):
        """Create mock bet repository."""
        repo = AsyncMock()
        return repo

    @pytest.fixture
    def use_case(self, mock_repository):
        """Create use case with mocked dependencies."""
        return UpdateBetStatusUseCase(mock_repository)

    @pytest.mark.asyncio
    async def test_update_bet_status_success(self, use_case, mock_repository):
        """Test successful status update."""
        mock_repository.find_by_id = AsyncMock(return_value={"id": "bet_123", "status": "Pendiente"})
        mock_repository.update_status = AsyncMock(return_value=True)

        result = await use_case.execute("bet_123", "Ganada")

        assert result is True
        mock_repository.find_by_id.assert_called_once_with("bet_123")
        mock_repository.update_status.assert_called_once_with("bet_123", "Ganada")

    @pytest.mark.asyncio
    async def test_update_bet_status_not_found(self, use_case, mock_repository):
        """Test updating non-existent bet raises error."""
        mock_repository.find_by_id = AsyncMock(return_value=None)

        with pytest.raises(ValueError, match="Bet not found"):
            await use_case.execute("bet_999", "Ganada")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", ["Ganada", "Perdida", "Anulada", "Cashout"])
    async def test_update_bet_status_invalid_transition(
        self, use_case, mock_repository, status
    ):
        """Test invalid status transition raises error."""
        mock_repository.find_by_id = AsyncMock(return_value={"status": status})

        with pytest.raises(ValueError, match="Cannot transition"):
            await use_case.execute("bet_123", "Perdida")
        mock_repository.update_status.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_update_bet_status_invalid_status_string(
        self, use_case, mock_repository
    ):
        """Test invalid status string raises error."""
        mock_repository.find_by_id = AsyncMock(return_value={"status": "Pendiente"})

        with pytest.raises(ValueError, match="Invalid status"):
            await use_case.execute("bet_123", "InvalidStatus")
        mock_repository.update_status.assert_not_awaited()

    async def test_unknown_stored_status_is_rejected(self, use_case, mock_repository):
        mock_repository.find_by_id.return_value = {"status": "unknown"}
        with pytest.raises(ValueError, match="Invalid stored bet status"):
            await use_case.execute("bet_123", "Ganada")
        mock_repository.update_status.assert_not_awaited()
