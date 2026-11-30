"""
Money Value Object

Immutable representation of monetary amounts with currency.
Following Value Object pattern: equality by value, immutable.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
import re


@dataclass(frozen=True)
class Money:
    """Represents a monetary amount with currency."""

    amount: Decimal
    currency: str = "EUR"

    def __post_init__(self):
        """Validate money value object."""
        if not isinstance(self.amount, Decimal):
            object.__setattr__(self, "amount", Decimal(str(self.amount)))

        if not self.amount.is_finite():
            raise ValueError("Money amount must be finite")

        if self.amount < 0:
            raise ValueError("Money amount cannot be negative")

        if not isinstance(self.currency, str) or len(self.currency) != 3:
            raise ValueError("Currency must be a 3-letter ISO code (e.g., EUR, USD)")

    def __str__(self) -> str:
        """String representation with currency symbol."""
        symbols = {"EUR": "€", "USD": "$", "GBP": "£"}
        symbol = symbols.get(self.currency, self.currency)
        return f"{symbol}{self.amount:.2f}"

    def __add__(self, other: "Money") -> "Money":
        """Add two money objects (same currency only)."""
        if self.currency != other.currency:
            raise ValueError(f"Cannot add {self.currency} and {other.currency}")
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        """Subtract two money objects (same currency only)."""
        if self.currency != other.currency:
            raise ValueError(f"Cannot subtract {self.currency} and {other.currency}")
        return Money(self.amount - other.amount, self.currency)

    def multiply(self, factor: Decimal) -> "Money":
        """Multiply money by a factor (for odds calculations)."""
        return Money(self.amount * factor, self.currency)

    @classmethod
    def from_string(cls, value: str, default_currency: str = "EUR") -> Optional["Money"]:
        """
        Parse money from string format.
        Examples: "€50", "$100", "50 EUR", "100.50", "1.234,56 EUR"
        """
        if not value or value == "No especificado":
            return None

        value = value.strip()

        # Extract currency symbol/code
        currency_map = {"€": "EUR", "$": "USD", "£": "GBP"}
        currency = default_currency

        for symbol, code in currency_map.items():
            if symbol in value:
                currency = code
                value = value.replace(symbol, "").strip()
                break

        # Accept a currency code before or after the amount.
        parts = value.split()
        if len(parts) == 2:
            if re.fullmatch(r"[A-Za-z]{3}", parts[1]):
                currency, value = parts[1].upper(), parts[0]
            elif re.fullmatch(r"[A-Za-z]{3}", parts[0]):
                currency, value = parts[0].upper(), parts[1]

        # Parse amount
        try:
            amount = Decimal(cls._normalize_amount(value))
            return cls(amount, currency)
        except (ValueError, ArithmeticError):
            return None

    @staticmethod
    def _normalize_amount(value: str) -> str:
        # With both separators, the last is decimal; validate thousands groups.
        if "," in value and "." in value:
            decimal_sep = "," if value.rfind(",") > value.rfind(".") else "."
            thousands_sep = "." if decimal_sep == "," else ","
            pattern = (
                rf"[+-]?[0-9]{{1,3}}(?:{re.escape(thousands_sep)}[0-9]{{3}})+"
                rf"{re.escape(decimal_sep)}[0-9]+"
            )
            if not re.fullmatch(pattern, value):
                raise ValueError("Invalid thousands grouping")
            value = value.replace(thousands_sep, "")
        return value.replace(",", ".")

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "amount": float(self.amount),
            "currency": self.currency,
            "formatted": str(self),
        }
