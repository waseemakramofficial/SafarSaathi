"""Enumerated values (SDD §15.1). Plain string constants so they map 1:1 to Postgres enums."""


class Role:
    RIDER = "rider"
    DRIVER = "driver"
    ADMIN = "admin"
    IDS = {"rider": 1, "driver": 2, "admin": 3}  # seeded in 002_seed.sql


class UserStatus:
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class DriverStatus:
    NOT_SUBMITTED = "NOT_SUBMITTED"
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class DocumentType:
    CNIC = "CNIC"
    DRIVING_LICENCE = "DRIVING_LICENCE"
    VEHICLE_REGISTRATION = "VEHICLE_REGISTRATION"
    ALL = (CNIC, DRIVING_LICENCE, VEHICLE_REGISTRATION)


class DocumentStatus:
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ALL = (PENDING, APPROVED, REJECTED)


class RideStatus:
    REQUESTED = "REQUESTED"
    ACCEPTED = "ACCEPTED"
    ARRIVED = "ARRIVED"
    STARTED = "STARTED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_DRIVER_FOUND = "NO_DRIVER_FOUND"
    ALL = (REQUESTED, ACCEPTED, ARRIVED, STARTED, COMPLETED, CANCELLED, NO_DRIVER_FOUND)
    ACTIVE = (REQUESTED, ACCEPTED, ARRIVED, STARTED)          # rider has a ride in progress
    DRIVER_ACTIVE = (ACCEPTED, ARRIVED, STARTED)              # driver is busy
    TERMINAL = (COMPLETED, CANCELLED, NO_DRIVER_FOUND)
    CANCELLABLE = (REQUESTED, ACCEPTED, ARRIVED)               # FR-BKG-12


class OfferStatus:
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class SosStatus:
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
