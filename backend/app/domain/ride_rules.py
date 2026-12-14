"""Ride state machine (FR-RST-01..04, SDD §9.7). Pure rules – no I/O."""
from __future__ import annotations

from app.domain.enums import RideStatus as S

# (from, to) -> who may make the change
TRANSITIONS: dict[tuple[str, str], str] = {
    (S.REQUESTED, S.ACCEPTED): "driver",          # via offer acceptance only
    (S.REQUESTED, S.CANCELLED): "rider",
    (S.REQUESTED, S.NO_DRIVER_FOUND): "system",
    (S.ACCEPTED, S.ARRIVED): "driver",
    (S.ACCEPTED, S.CANCELLED): "rider_or_driver",
    (S.ARRIVED, S.STARTED): "driver",
    (S.ARRIVED, S.CANCELLED): "rider_or_driver",
    (S.STARTED, S.COMPLETED): "driver",
}

TIMESTAMP_FIELD = {
    S.ACCEPTED: "accepted_at",
    S.ARRIVED: "arrived_at",
    S.STARTED: "started_at",
    S.COMPLETED: "completed_at",
    S.CANCELLED: "cancelled_at",
}


def is_allowed(from_status: str, to_status: str) -> bool:
    return (from_status, to_status) in TRANSITIONS


def actor_allowed(from_status: str, to_status: str, role: str) -> bool:
    """role is 'rider', 'driver' or 'system'."""
    who = TRANSITIONS.get((from_status, to_status))
    if who is None:
        return False
    return who == role or (who == "rider_or_driver" and role in ("rider", "driver"))
