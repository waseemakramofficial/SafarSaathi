"""Fare calculation (FR-BKG-07/08, SDD §9.5).

fare = base + distance_km × per_km + duration_min × per_minute, rounded UP to a whole PKR,
and not less than the minimum fare when one is configured. Charges are shown to 2 decimals
and the total is the ceiling of their sum, so the breakdown always adds up (AC-BKG-02).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

TWO_DP = Decimal("0.01")


def _d(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def round2(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class FareRates:
    base_fare: Decimal
    per_km_rate: Decimal
    per_minute_rate: Decimal
    minimum_fare: Decimal | None = None
    currency: str = "PKR"


@dataclass(frozen=True)
class FareBreakdown:
    base: Decimal
    distance_charge: Decimal
    time_charge: Decimal
    total: Decimal
    currency: str
    minimum_applied: bool = False

    def as_dict(self) -> dict:
        return {
            "base": float(self.base),
            "distance_charge": float(self.distance_charge),
            "time_charge": float(self.time_charge),
            "total": float(self.total),
            "currency": self.currency,
        }


def calculate_fare(distance_meters: int, duration_seconds: int, rates: FareRates) -> FareBreakdown:
    if distance_meters <= 0 or duration_seconds <= 0:
        raise ValueError("distance and duration must be positive")
    base = round2(_d(rates.base_fare))
    distance_charge = round2(Decimal(distance_meters) / Decimal(1000) * _d(rates.per_km_rate))
    time_charge = round2(Decimal(duration_seconds) / Decimal(60) * _d(rates.per_minute_rate))
    total = Decimal(math.ceil(base + distance_charge + time_charge))
    minimum_applied = False
    if rates.minimum_fare is not None:
        minimum = Decimal(math.ceil(_d(rates.minimum_fare)))
        if total < minimum:
            total, minimum_applied = minimum, True
    return FareBreakdown(base, distance_charge, time_charge, round2(total), rates.currency, minimum_applied)
