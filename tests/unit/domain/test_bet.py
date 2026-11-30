"""
Unit Tests for Bet Entity
"""

import pytest
from decimal import Decimal
from datetime import datetime

from domain.entities import Bet, BetImage, ForwardMetadata
from domain.value_objects import Money, Odds, BetStatus
from domain.services import BetValidator


class TestBet:

    def test_analysis_zero_replaces_previous_amounts(self):
        bet = Bet.create_from_telegram(123, "user", 456)
        bet.stake = Money(Decimal("50"))
        bet.potential_profit = Money(Decimal("100"))

        bet.update_from_analysis({"Monto_Apostado": 0, "Ganancia_Potencial": 0})

        assert bet.stake.amount == 0
        assert bet.potential_profit.amount == 0

    def test_create_bet_from_telegram(self):
        """Test creating a bet from Telegram message."""
        bet = Bet.create_from_telegram(
            telegram_user_id=12345,
            telegram_username="testuser",
            telegram_message_id=67890,
        )

        assert bet.telegram_user_id == 12345
        assert bet.telegram_username == "testuser"
        assert bet.telegram_message_id == 67890
        assert bet.status.is_pending()

    def test_add_image_to_bet(self):
        """Test adding an image to a bet."""
        bet = Bet.create_from_telegram(123, "user", 456)
        image = BetImage(filename="test.jpg")

        bet.add_image(image)

        assert bet.has_images
        assert len(bet.images) == 1
        assert bet.primary_image == image

    def test_add_invalid_image_raises_error(self):
        """Test that invalid image format raises error."""
        bet = Bet.create_from_telegram(123, "user", 456)
        image = BetImage(filename="test.txt")  # Invalid extension

        with pytest.raises(ValueError, match="Invalid image format"):
            bet.add_image(image)

    def test_update_status_valid_transition(self):
        """Test valid status transition."""
        bet = Bet.create_from_telegram(123, "user", 456)

        new_status = BetStatus.won()
        bet.update_status(new_status)

        assert bet.status.is_won()

    def test_update_status_invalid_transition(self):
        """Test that settled bets cannot change status."""
        bet = Bet.create_from_telegram(123, "user", 456)
        bet.update_status(BetStatus.won())

        with pytest.raises(ValueError, match="Cannot transition"):
            bet.update_status(BetStatus.lost())

    def test_calculate_profit(self):
        """Test profit calculation."""
        bet = Bet.create_from_telegram(123, "user", 456)
        bet.stake = Money(Decimal("100"), "EUR")
        bet.odds = Odds(Decimal("2.50"))

        profit = bet.calculate_profit()

        assert profit.amount == Decimal("150")  # 100 * (2.50 - 1)
        assert profit.currency == "EUR"

    def test_expected_return(self):
        """Test expected return calculation."""
        bet = Bet.create_from_telegram(123, "user", 456)
        bet.stake = Money(Decimal("100"), "EUR")
        bet.potential_profit = Money(Decimal("150"), "EUR")

        expected = bet.expected_return

        assert expected.amount == Decimal("250")  # 100 + 150

    def test_update_from_analysis(self):
        """Test updating bet from analysis data."""
        bet = Bet.create_from_telegram(123, "user", 456)

        analysis_data = {
            "evento": "Real Madrid vs Barcelona",
            "tipo_apuesta": "1X2",
            "cuota": "2.50",
            "monto": "€100",
            "ganancia_potencial": "€250",
            "estado": "Pendiente",
        }

        bet.update_from_analysis(analysis_data)

        assert bet.event == "Real Madrid vs Barcelona"
        assert bet.bet_type == "1X2"
        assert bet.odds.value == Decimal("2.50")
        assert bet.stake.amount == Decimal("100")
        assert bet.potential_profit.amount == Decimal("150")
        assert bet.status.is_pending()

    @pytest.mark.parametrize("date, expected", [
        ("2024-12-20", datetime(2024, 12, 20)),
        ("20/12/2024", datetime(2024, 12, 20)),
        (None, None),
        ("No especificado", None),
    ])
    def test_event_date_from_analysis(self, date, expected):
        bet = Bet()
        bet.update_from_analysis({"Fecha_Evento": date})
        assert bet.event_date == expected

    @pytest.mark.parametrize("date, previous", [
        ("31/02/2024", None),
        ("private-date", None),
        ("private-date", datetime(2024, 12, 20)),
    ])
    def test_invalid_optional_date_is_ignored_with_warning(self, date, previous, caplog):
        bet = Bet(event_date=previous)
        analysis = {"Fecha_Evento": date}

        bet.update_from_analysis(analysis)

        assert bet.event_date == previous
        assert bet.raw_analysis == analysis
        assert any(
            record.levelname == "WARNING" and "Fecha_Evento" in record.message
            for record in caplog.records
        )
        assert date not in caplog.text

    @pytest.mark.parametrize("analysis", [
        {"Estado_Apuesta": "unknown"},
        {"Cuota": "NaN"},
        {"Cuota": "Infinity"},
        {"Monto_Apostado": "invalid"},
        {"Ganancia_Potencial": "90"},
        {"Monto_Apostado": "USD 50", "Ganancia_Potencial": "EUR 90"},
        {"Monto_Apostado": "USD 50", "Cuota": "1.80", "Ganancia_Potencial": "EUR 90"},
        {"Monto_Apostado": "50", "Ganancia_Potencial": "40"},
        {"Monto_Apostado": "50", "Ganancia_Potencial": "invalid"},
    ])
    def test_invalid_analysis_raises(self, analysis):
        with pytest.raises(ValueError):
            Bet().update_from_analysis(analysis)

    @pytest.mark.parametrize("gross", ["90", None, "No especificado"])
    def test_gross_return_is_converted_to_net_profit_in_stake_currency(self, gross):
        bet = Bet()
        bet.update_from_analysis({
            "Evento": "Test", "Monto_Apostado": "USD 50", "Cuota": "1.80",
            "Ganancia_Potencial": gross,
        })
        BetValidator.validate_or_raise(bet)
        assert bet.potential_profit == Money(Decimal("40"), "USD")
        assert bet.expected_return == Money(Decimal("90"), "USD")

    @pytest.mark.parametrize("gross, expected_profit, warned", [
        ("89.99", "39.99", False),
        ("90.01", "40.01", False),
        ("90.02", "40", True),
        ("40", "40", True),
        ("0", "40", True),
        ("private-return", "40", True),
    ])
    def test_analysis_return_is_normalized_without_losing_raw_data(
        self, gross, expected_profit, warned, caplog
    ):
        bet = Bet()
        analysis = {
            "Evento": "private-event", "Monto_Apostado": "USD 50", "Cuota": "1.80",
            "Ganancia_Potencial": gross,
        }

        bet.update_from_analysis(analysis)

        BetValidator.validate_or_raise(bet)
        assert bet.potential_profit == Money(Decimal(expected_profit), "USD")
        assert bet.raw_analysis["Ganancia_Potencial"] == gross
        assert any(
            record.levelname == "WARNING" and "Ganancia_Potencial" in record.message
            for record in caplog.records
        ) is warned
        assert "private-event" not in caplog.text
        assert "private-return" not in caplog.text

    @pytest.mark.parametrize("field", ["Evento", "Monto_Apostado", "Cuota"])
    def test_persistence_validation_requires_core_fields(self, field):
        analysis = {"Evento": "Test", "Monto_Apostado": "50", "Cuota": "1.80"}
        del analysis[field]
        bet = Bet()
        bet.update_from_analysis(analysis)
        with pytest.raises(ValueError, match="required"):
            BetValidator.validate_or_raise(bet)

    @pytest.mark.parametrize("gross, valid", [("89.99", True), ("90.01", True), ("90.02", False)])
    def test_profit_consistency_rounding_tolerance(self, gross, valid):
        bet = Bet(
            event="Test", stake=Money(Decimal("50")), odds=Odds(Decimal("1.80")),
            potential_profit=Money(Decimal(gross) - Decimal("50")),
        )
        assert BetValidator.validate_bet(bet)[0] is valid

    def test_profit_currency_must_match_stake(self):
        bet = Bet(event="Test", stake=Money(Decimal("50"), "EUR"), odds=Odds(Decimal("1.8")),
                  potential_profit=Money(Decimal("40"), "USD"))
        with pytest.raises(ValueError, match="same currency"):
            BetValidator.validate_or_raise(bet)

    def test_is_from_forwarded_message(self):
        """Test checking if bet is from forwarded message."""
        metadata = ForwardMetadata(
            unique_identifier="USER_123",
            is_forwarded=True,
            origin_sender_name="Original User",
        )

        bet = Bet.create_from_telegram(123, "user", 456, forward_metadata=metadata)

        assert bet.is_from_forwarded_message

    def test_to_dict_serialization(self):
        """Test dictionary serialization."""
        bet = Bet.create_from_telegram(123, "testuser", 456)
        bet.stake = Money(Decimal("100"), "EUR")
        bet.odds = Odds(Decimal("2.50"))

        data = bet.to_dict()

        assert data["telegram_user_id"] == 123
        assert data["telegram_username"] == "testuser"
        assert data["stake"]["amount"] == 100.0
        assert data["odds"]["value"] == 2.50
        assert "created_at" in data
