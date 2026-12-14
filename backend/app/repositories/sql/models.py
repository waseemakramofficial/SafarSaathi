"""SQLAlchemy 2.0 ORM models mirroring database/001_schema.sql.

The SQL file is authoritative: these models never create tables (no create_all in
production). Only the columns the application reads or writes are mapped for the
ride tables; the rest stay untouched until the next increment.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (BigInteger, Boolean, Date, DateTime, Identity, Integer, Numeric, SmallInteger,
                        String, Text)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

user_status = ENUM("ACTIVE", "SUSPENDED", name="user_status", create_type=False)
driver_status = ENUM("NOT_SUBMITTED", "PENDING", "VERIFIED", "REJECTED", name="driver_status", create_type=False)
document_type = ENUM("CNIC", "DRIVING_LICENCE", "VEHICLE_REGISTRATION", name="document_type", create_type=False)
document_status = ENUM("PENDING", "APPROVED", "REJECTED", name="document_status", create_type=False)
ride_status = ENUM("REQUESTED", "ACCEPTED", "ARRIVED", "STARTED", "COMPLETED", "CANCELLED", "NO_DRIVER_FOUND",
                   name="ride_status", create_type=False)

TZ = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(100))
    mobile_number: Mapped[str] = mapped_column(String(15))
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(Text)
    profile_photo_path: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(user_status)
    failed_login_count: Mapped[int] = mapped_column(Integer)
    last_failed_login_at: Mapped[datetime | None] = mapped_column(TZ)
    locked_until: Mapped[datetime | None] = mapped_column(TZ)
    last_login_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ)
    updated_at: Mapped[datetime] = mapped_column(TZ)


class UserRoleRow(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    role_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    assigned_at: Mapped[datetime] = mapped_column(TZ)


class RefreshTokenRow(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    token_hash: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(TZ)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    revoked_at: Mapped[datetime | None] = mapped_column(TZ)
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    device_info: Mapped[str | None] = mapped_column(String(200))


class DriverProfileRow(Base):
    __tablename__ = "driver_profiles"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    status: Mapped[str] = mapped_column(driver_status)
    is_available: Mapped[bool] = mapped_column(Boolean)
    last_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    last_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    last_location_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ)
    updated_at: Mapped[datetime] = mapped_column(TZ)


class VehicleRow(Base):
    __tablename__ = "vehicles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    registration_number: Mapped[str] = mapped_column(String(20))
    make: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(50))
    color: Mapped[str] = mapped_column(String(30))
    manufacture_year: Mapped[int] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(TZ)


class DocumentRow(Base):
    __tablename__ = "verification_documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    document_type: Mapped[str] = mapped_column(document_type)
    document_number: Mapped[str | None] = mapped_column(String(30))
    expiry_date: Mapped[date | None] = mapped_column(Date)
    front_file_path: Mapped[str] = mapped_column(Text)
    back_file_path: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(document_status)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    is_latest: Mapped[bool] = mapped_column(Boolean)
    submitted_at: Mapped[datetime] = mapped_column(TZ)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(TZ)


class FareConfigRow(Base):
    __tablename__ = "fare_config"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    base_fare: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    per_km_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    per_minute_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    minimum_fare: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3))
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(TZ)


class AppSettingRow(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(TZ)


class AuditLogRow(Base):
    __tablename__ = "admin_audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    admin_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(50))
    target_type: Mapped[str | None] = mapped_column(String(30))
    target_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(TZ)


COORD = Numeric(9, 6, asdecimal=False)  # coordinates come back as float


class RideRow(Base):
    __tablename__ = "rides"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    rider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    fare_config_id: Mapped[int] = mapped_column(BigInteger)
    pickup_address: Mapped[str | None] = mapped_column(String(255))
    destination_address: Mapped[str | None] = mapped_column(String(255))
    pickup_latitude: Mapped[float] = mapped_column(COORD)
    pickup_longitude: Mapped[float] = mapped_column(COORD)
    destination_latitude: Mapped[float] = mapped_column(COORD)
    destination_longitude: Mapped[float] = mapped_column(COORD)
    route_polyline: Mapped[str] = mapped_column(Text)
    distance_meters: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[int] = mapped_column(Integer)
    fare_base: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    fare_distance_charge: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    fare_time_charge: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    fare_total: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(ride_status)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    cancellation_reason: Mapped[str | None] = mapped_column(String(200))
    requested_at: Mapped[datetime] = mapped_column(TZ)
    accepted_at: Mapped[datetime | None] = mapped_column(TZ)
    arrived_at: Mapped[datetime | None] = mapped_column(TZ)
    started_at: Mapped[datetime | None] = mapped_column(TZ)
    completed_at: Mapped[datetime | None] = mapped_column(TZ)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZ)
    updated_at: Mapped[datetime] = mapped_column(TZ)


offer_status = ENUM("PENDING", "ACCEPTED", "REJECTED", "EXPIRED", "CANCELLED", name="offer_status", create_type=False)


class RideOfferRow(Base):
    __tablename__ = "ride_offers"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ride_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    driver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    sequence_no: Mapped[int] = mapped_column(SmallInteger)
    distance_to_pickup_m: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(offer_status)
    offered_at: Mapped[datetime] = mapped_column(TZ)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    responded_at: Mapped[datetime | None] = mapped_column(TZ)


class RideStatusHistoryRow(Base):
    __tablename__ = "ride_status_history"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ride_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    from_status: Mapped[str | None] = mapped_column(ride_status)
    to_status: Mapped[str] = mapped_column(ride_status)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    changed_at: Mapped[datetime] = mapped_column(TZ)


class RatingRow(Base):
    __tablename__ = "ratings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ride_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    rater_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    ratee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    rater_role: Mapped[str] = mapped_column(String(10))
    stars: Mapped[int] = mapped_column(SmallInteger)
    comment: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(TZ)


class EmergencyContactRow(Base):
    __tablename__ = "emergency_contacts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(100))
    mobile_number: Mapped[str] = mapped_column(String(15))
    relationship: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(TZ)


class SosEventRow(Base):
    __tablename__ = "sos_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ride_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    latitude: Mapped[float | None] = mapped_column(COORD)
    longitude: Mapped[float | None] = mapped_column(COORD)
    status: Mapped[str] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TZ)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(TZ)
