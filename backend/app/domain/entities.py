"""Domain entities. Field names equal database column names (SDD §15) so the SQL
repositories can map rows generically."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from app.core.clock import utcnow
from app.domain.enums import DocumentStatus, DriverStatus, UserStatus


def new_id() -> uuid.UUID:
    return uuid.uuid4()


@dataclass
class User:
    full_name: str
    mobile_number: str
    password_hash: str
    email: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    profile_photo_path: str | None = None
    status: str = UserStatus.ACTIVE
    failed_login_count: int = 0
    last_failed_login_at: datetime | None = None
    locked_until: datetime | None = None
    last_login_at: datetime | None = None
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)


@dataclass
class RefreshToken:
    user_id: uuid.UUID
    token_hash: str
    expires_at: datetime
    id: uuid.UUID = field(default_factory=new_id)
    issued_at: datetime = field(default_factory=utcnow)
    revoked_at: datetime | None = None
    replaced_by: uuid.UUID | None = None
    device_info: str | None = None


@dataclass
class DriverProfile:
    user_id: uuid.UUID
    status: str = DriverStatus.NOT_SUBMITTED
    is_available: bool = False
    last_latitude: Decimal | None = None
    last_longitude: Decimal | None = None
    last_location_at: datetime | None = None
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)


@dataclass
class Vehicle:
    driver_id: uuid.UUID
    registration_number: str
    make: str
    model: str
    color: str
    manufacture_year: int
    id: uuid.UUID = field(default_factory=new_id)
    is_active: bool = True
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class VerificationDocument:
    user_id: uuid.UUID
    document_type: str
    front_file_path: str
    id: uuid.UUID = field(default_factory=new_id)
    vehicle_id: uuid.UUID | None = None
    document_number: str | None = None
    expiry_date: date | None = None
    back_file_path: str | None = None
    status: str = DocumentStatus.PENDING
    rejection_reason: str | None = None
    is_latest: bool = True
    submitted_at: datetime = field(default_factory=utcnow)
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None


@dataclass
class FareConfig:
    id: int
    base_fare: Decimal
    per_km_rate: Decimal
    per_minute_rate: Decimal
    minimum_fare: Decimal | None = None
    currency: str = "PKR"
    is_active: bool = True
    created_by: uuid.UUID | None = None
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class AuditLog:
    admin_id: uuid.UUID
    action: str
    target_type: str | None = None
    target_id: str | None = None
    details: dict | None = None
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Ride:
    rider_id: uuid.UUID
    fare_config_id: int
    pickup_latitude: float
    pickup_longitude: float
    destination_latitude: float
    destination_longitude: float
    route_polyline: str
    distance_meters: int
    duration_seconds: int
    fare_base: Decimal
    fare_distance_charge: Decimal
    fare_time_charge: Decimal
    fare_total: Decimal
    id: uuid.UUID = field(default_factory=new_id)
    driver_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    pickup_address: str | None = None
    destination_address: str | None = None
    status: str = "REQUESTED"
    cancelled_by: uuid.UUID | None = None
    cancellation_reason: str | None = None
    requested_at: datetime = field(default_factory=utcnow)
    accepted_at: datetime | None = None
    arrived_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    updated_at: datetime = field(default_factory=utcnow)


@dataclass
class RideOffer:
    ride_id: uuid.UUID
    driver_id: uuid.UUID
    sequence_no: int
    distance_to_pickup_m: int
    expires_at: datetime
    id: uuid.UUID = field(default_factory=new_id)
    status: str = "PENDING"
    offered_at: datetime = field(default_factory=utcnow)
    responded_at: datetime | None = None


@dataclass
class RideStatusChange:
    ride_id: uuid.UUID
    from_status: str | None
    to_status: str
    changed_by: uuid.UUID | None = None
    changed_at: datetime = field(default_factory=utcnow)


@dataclass
class Rating:
    ride_id: uuid.UUID
    rater_id: uuid.UUID
    ratee_id: uuid.UUID
    rater_role: str
    stars: int
    comment: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class EmergencyContact:
    user_id: uuid.UUID
    name: str
    mobile_number: str
    relationship: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class SosEvent:
    user_id: uuid.UUID
    ride_id: uuid.UUID | None = None
    latitude: float | None = None
    longitude: float | None = None
    status: str = "OPEN"
    note: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    resolved_by: uuid.UUID | None = None
    resolved_at: datetime | None = None
