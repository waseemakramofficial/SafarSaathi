"""Distance-proportional fare splitting for a shared ride (proposal §5, §7.4, §10.3).

Increment 1b ships this as a tested calculator and preview endpoint; the matching engine
that creates shared rides is Increment 3.

Rules:
1. The route is cut at every pickup and drop-off point. Each segment costs
   km × per_km + minutes × per_minute, minutes being proportional to distance.
2. A segment's cost is shared equally by the passengers on board during it; a stretch
   with nobody on board is shared equally by everyone.
3. The base fare is shared equally.
4. A sharing discount is applied, and no passenger pays more than their individual fare
   for the same distance (the individual fare uses the normal fare rules).
5. Shares are rounded up to whole PKR.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from app.domain.fare import FareRates, calculate_fare


@dataclass(frozen=True)
class Passenger:
    label: str
    pickup_at_m: int
    dropoff_at_m: int


@dataclass(frozen=True)
class Share:
    label: str
    distance_m: int
    individual_fare: Decimal
    shared_fare: Decimal

    @property
    def saving(self) -> Decimal:
        return self.individual_fare - self.shared_fare

    def as_dict(self) -> dict:
        return {"label": self.label, "distance_meters": self.distance_m,
                "individual_fare": float(self.individual_fare), "shared_fare": float(self.shared_fare),
                "saving": float(self.saving)}


def split_fare(route_distance_m: int, route_duration_s: int, passengers: list[Passenger],
               rates: FareRates, discount_percent: Decimal = Decimal("10")) -> list[Share]:
    if route_distance_m <= 0 or route_duration_s <= 0:
        raise ValueError("route distance and duration must be positive")
    if not 2 <= len(passengers) <= 4:
        raise ValueError("2 to 4 passengers")
    for p in passengers:
        if not 0 <= p.pickup_at_m < p.dropoff_at_m <= route_distance_m:
            raise ValueError(f"invalid pickup/drop-off for {p.label}")
    if not Decimal(0) <= discount_percent <= Decimal(50):
        raise ValueError("discount must be 0-50%")

    per_km = Decimal(str(rates.per_km_rate))
    per_min = Decimal(str(rates.per_minute_rate))
    seconds_per_m = Decimal(route_duration_s) / Decimal(route_distance_m)

    cuts = sorted({0, route_distance_m, *[p.pickup_at_m for p in passengers], *[p.dropoff_at_m for p in passengers]})
    raw = {p.label: Decimal(0) for p in passengers}
    for start, end in zip(cuts, cuts[1:]):
        length = Decimal(end - start)
        cost = length / 1000 * per_km + length * seconds_per_m / 60 * per_min
        on_board = [p for p in passengers if p.pickup_at_m <= start and p.dropoff_at_m >= end]
        sharers = on_board or passengers
        for p in sharers:
            raw[p.label] += cost / len(sharers)

    base_each = Decimal(str(rates.base_fare)) / len(passengers)
    factor = (Decimal(100) - discount_percent) / 100
    shares = []
    for p in passengers:
        distance = p.dropoff_at_m - p.pickup_at_m
        duration = max(1, int(round(distance * float(seconds_per_m))))
        individual = calculate_fare(distance, duration, rates).total
        shared = Decimal(math.ceil((base_each + raw[p.label]) * factor))
        shares.append(Share(p.label, distance, individual, min(shared, individual)))
    return shares
