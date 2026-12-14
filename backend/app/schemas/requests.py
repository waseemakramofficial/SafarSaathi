"""Request bodies (shape only – business validation lives in app/domain/validators.py,
so the same rules apply whatever the transport)."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Body(BaseModel):
    model_config = ConfigDict(extra="ignore", str_max_length=1000)


class RegisterIn(_Body):
    full_name: str = Field(examples=["Ayesha Khan"])
    mobile_number: str = Field(examples=["03001234567"])
    password: str = Field(examples=["Passw0rdX"])
    email: str | None = Field(default=None, examples=["ayesha@example.com"])


class LoginIn(_Body):
    mobile_number: str = Field(examples=["03001234567"])
    password: str = Field(examples=["Passw0rdX"])
    device_info: str | None = None


class RefreshIn(_Body):
    refresh_token: str


class ProfilePatchIn(BaseModel):
    """Only these two fields; anything else (roles, status, mobile) is rejected (AC-PRF-01)."""
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = None
    email: str | None = None


class VehicleIn(_Body):
    registration_number: str = Field(examples=["ABC-123"])
    make: str = Field(examples=["Suzuki"])
    model: str = Field(examples=["Cultus"])
    color: str = Field(examples=["White"])
    manufacture_year: int = Field(examples=[2019])


class PointIn(_Body):
    latitude: float = Field(examples=[33.6938])
    longitude: float = Field(examples=[73.0652])
    address: str | None = Field(default=None, max_length=255)


class EstimateIn(_Body):
    pickup: PointIn
    destination: PointIn


class RejectIn(_Body):
    reason: str = Field(examples=["Image is blurred; please resubmit"])


# ---------------------------------------------------------------- increment 1b
class BookIn(_Body):
    pickup: PointIn
    destination: PointIn


class CancelIn(_Body):
    reason: str | None = None


class AvailabilityIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    is_available: bool


class LocationIn(_Body):
    latitude: float
    longitude: float


class RejectOfferIn(_Body):
    reason: str | None = None


class RatingIn(_Body):
    stars: int
    comment: str | None = None


class SosIn(_Body):
    latitude: float | None = None
    longitude: float | None = None


class ChangePasswordIn(_Body):
    current_password: str
    new_password: str


class ContactIn(_Body):
    name: str
    mobile_number: str
    relationship: str | None = None


class SplitPassengerIn(_Body):
    label: str | None = None
    pickup_at_m: int
    dropoff_at_m: int


class SplitIn(_Body):
    distance_meters: int
    duration_seconds: int
    passengers: list[SplitPassengerIn]
    discount_percent: float = 10


class UserStatusIn(_Body):
    status: str
    reason: str | None = None


class FareConfigIn(_Body):
    base_fare: float
    per_km_rate: float
    per_minute_rate: float
    minimum_fare: float | None = None


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    settings: dict[str, int]


class ResolveSosIn(_Body):
    note: str
