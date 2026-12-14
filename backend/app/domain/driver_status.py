"""Driver status derivation (SDD §9.3, FR-VER-09, FR-ADM-07).

Inputs are the statuses of the LATEST submission of each required document
(None = never submitted). Precedence:
  1. any REJECTED                 -> REJECTED
  2. fewer than three submitted   -> NOT_SUBMITTED
  3. all three APPROVED           -> VERIFIED
  4. otherwise (some PENDING)     -> PENDING
"""
from __future__ import annotations

from app.domain.enums import DocumentStatus, DriverStatus


def derive_driver_status(cnic: str | None, licence: str | None, registration: str | None) -> str:
    statuses = (cnic, licence, registration)
    if DocumentStatus.REJECTED in statuses:
        return DriverStatus.REJECTED
    if any(s is None for s in statuses):
        return DriverStatus.NOT_SUBMITTED
    if all(s == DocumentStatus.APPROVED for s in statuses):
        return DriverStatus.VERIFIED
    return DriverStatus.PENDING
