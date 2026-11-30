"""
Bet Entity (Aggregate Root)

Core domain entity representing a sports bet.
Encapsulates all bet-related business logic and validation.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from decimal import Decimal
import logging

from ..value_objects import Money, Odds, BetStatus
from .bet_image import BetImage
from .forward_metadata import ForwardMetadata


logger = logging.getLogger(__name__)


@dataclass
class Bet:
    """
    Aggregate Root for Bet domain.

    A Bet represents a sports betting transaction with associated
    images, analysis, and metadata.
    """

    # Identity
    id: Optional[str] = None

    # Core bet information
    event: str = "No especificado"
    bet_type: str = "No especificado"
    stake: Optional[Money] = None
    odds: Optional[Odds] = None
    potential_profit: Optional[Money] = None

    # Status
    status: BetStatus = field(default_factory=BetStatus.pending)

    # Associated entities
    images: List[BetImage] = field(default_factory=list)
    forward_metadata: Optional[ForwardMetadata] = None

    # Telegram metadata
    telegram_user_id: Optional[int] = None
    telegram_username: Optional[str] = None
    telegram_message_id: Optional[int] = None

    # Timestamps
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    event_date: Optional[datetime] = None

    # Additional data
    notes: Optional[str] = None
    raw_analysis: Optional[Dict[str, Any]] = None

    @property
    def has_images(self) -> bool:
        """Check if bet has associated images."""
        return len(self.images) > 0

    @property
    def primary_image(self) -> Optional[BetImage]:
        """Get the first/primary image."""
        return self.images[0] if self.images else None

    @property
    def is_analyzed(self) -> bool:
        """Check if bet has been analyzed."""
        return bool(
            self.raw_analysis or (self.primary_image and self.primary_image.is_analyzed)
        )

    @property
    def is_from_forwarded_message(self) -> bool:
        """Check if bet was created from a forwarded message."""
        return bool(self.forward_metadata and self.forward_metadata.is_forwarded)

    @property
    def expected_return(self) -> Optional[Money]:
        """Calculate expected return (stake + profit)."""
        if not self.stake or not self.potential_profit:
            return None
        return self.stake + self.potential_profit

    def add_image(self, image: BetImage) -> None:
        """Add an image to the bet."""
        if not image.is_valid_image:
            raise ValueError(f"Invalid image format: {image.filename}")
        self.images.append(image)
        self.updated_at = datetime.now()

    def update_status(self, new_status: BetStatus) -> None:
        """
        Update bet status with validation.

        Args:
            new_status: New status to set

        Raises:
            ValueError: If status transition is invalid
        """
        if not self.status.can_transition_to(new_status):
            raise ValueError(
                f"Cannot transition from {self.status} to {new_status}. "
                "Settled bets cannot change status."
            )

        self.status = new_status
        self.updated_at = datetime.now()

    def calculate_profit(self) -> Optional[Money]:
        """
        Calculate theoretical potential profit based on stake and odds.
        Formula: stake * (odds - 1)
        """
        if not self.stake or not self.odds:
            return None

        profit_factor = self.odds.calculate_profit_factor()
        return self.stake.multiply(profit_factor)

    def set_forward_metadata(self, metadata: ForwardMetadata) -> None:
        """Set forwarding metadata for the bet."""
        self.forward_metadata = metadata
        self.updated_at = datetime.now()

    def update_from_analysis(self, analysis_data: Dict[str, Any]) -> None:
        """
        Update bet details from image analysis results.

        Args:
            analysis_data: Dictionary with analyzed bet information
        """
        self.raw_analysis = analysis_data

        def get_field(*keys: str) -> Any:
            for key in keys:
                if key in analysis_data:
                    value = analysis_data[key]
                    if value is None or str(value).strip().casefold() in ("", "no especificado"):
                        return None
                    return value
            return None

        evento = get_field("Evento", "evento")
        if evento is not None:
            if not isinstance(evento, str):
                raise ValueError("Invalid event description")
            self.event = evento.strip()

        tipo_apuesta = get_field("tipo_apuesta", "Tipo_Apuesta")
        if tipo_apuesta:
            self.bet_type = str(tipo_apuesta)

        cuota = get_field("Cuota", "cuota")
        if cuota is not None:
            odds = Odds.from_string(str(cuota))
            if odds is None:
                raise ValueError("Invalid odds in analysis")
            self.odds = odds

        monto = get_field("Monto_Apostado", "monto", "Monto")
        if monto is not None:
            stake = Money.from_string(str(monto), analysis_data.get("currency", "EUR"))
            if stake is None:
                raise ValueError("Invalid stake in analysis")
            self.stake = stake

        calculated_profit = self.calculate_profit()
        gross_return = get_field("Ganancia_Potencial", "ganancia_potencial", "Ganancia")
        if gross_return is not None:
            if self.stake is None:
                raise ValueError("Stake is required to interpret gross return")
            returned = Money.from_string(str(gross_return), self.stake.currency)
            if returned is not None and returned.currency != self.stake.currency:
                raise ValueError("Stake and gross return must use the same currency")
            if calculated_profit is not None and (
                returned is None
                or returned.amount < self.stake.amount
                or abs(returned.amount - self.stake.amount - calculated_profit.amount) > Decimal("0.01")
            ):
                self.potential_profit = calculated_profit
                logger.warning(
                    "Ganancia_Potencial no interpretable o incompatible; "
                    "beneficio potencial calculado desde importe y cuota"
                )
            else:
                if returned is None:
                    raise ValueError("Invalid gross return in analysis")
                if returned.amount < self.stake.amount:
                    raise ValueError("Potential gross return cannot be less than stake")
                self.potential_profit = returned - self.stake
        elif calculated_profit is not None:
            self.potential_profit = calculated_profit

        estado = get_field("Estado_Apuesta", "estado", "Estado")
        if estado is not None:
            status = BetStatus.from_string(str(estado))
            if status is None:
                raise ValueError("Invalid bet status in analysis")
            self.status = status

        fecha = get_field("Fecha_Evento", "fecha", "Fecha")
        if fecha is not None:
            try:
                text = str(fecha).strip()
                self.event_date = (
                    datetime.strptime(text, "%d/%m/%Y")
                    if "/" in text else datetime.fromisoformat(text)
                )
            except ValueError:
                logger.warning(
                    "Fecha_Evento no interpretable; se ignora el valor extraido "
                    "sin sustituirlo por la fecha actual"
                )

        self.updated_at = datetime.now()

    @classmethod
    def create_from_telegram(
        cls,
        telegram_user_id: int,
        telegram_username: Optional[str],
        telegram_message_id: int,
        image: Optional[BetImage] = None,
        forward_metadata: Optional[ForwardMetadata] = None,
    ) -> "Bet":
        """
        Create a new bet from a Telegram message.

        Args:
            telegram_user_id: Telegram user ID
            telegram_username: Telegram username
            telegram_message_id: Telegram message ID
            image: Optional initial image
            forward_metadata: Optional forwarding metadata

        Returns:
            New Bet instance
        """
        bet = cls(
            telegram_user_id=telegram_user_id,
            telegram_username=telegram_username,
            telegram_message_id=telegram_message_id,
            forward_metadata=forward_metadata,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        if image:
            bet.add_image(image)

        return bet

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "event": self.event,
            "bet_type": self.bet_type,
            "stake": self.stake.to_dict() if self.stake else None,
            "odds": self.odds.to_dict() if self.odds else None,
            "potential_profit": (
                self.potential_profit.to_dict() if self.potential_profit else None
            ),
            "status": self.status.to_dict(),
            "images": [img.to_dict() for img in self.images],
            "forward_metadata": (
                self.forward_metadata.to_dict() if self.forward_metadata else None
            ),
            "telegram_user_id": self.telegram_user_id,
            "telegram_username": self.telegram_username,
            "telegram_message_id": self.telegram_message_id,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "notes": self.notes,
            "has_images": self.has_images,
            "is_analyzed": self.is_analyzed,
            "is_from_forwarded_message": self.is_from_forwarded_message,
            "expected_return": (
                self.expected_return.to_dict() if self.expected_return else None
            ),
        }
