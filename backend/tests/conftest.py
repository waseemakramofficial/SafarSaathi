import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.security import TokenManager  # noqa: E402
from app.domain.entities import User  # noqa: E402
from app.domain.enums import Role  # noqa: E402
from app.services.admin_service import AdminService  # noqa: E402
from app.services.auth_service import AuthService, CurrentUser  # noqa: E402
from app.services.estimate_service import EstimateService  # noqa: E402
from app.services.profile_service import ProfileService  # noqa: E402
from app.services.verification_service import VerificationService  # noqa: E402
from tests.support.fakes import FakeDirections, FakeStorage, FastHasher  # noqa: E402
from tests.support.memory import MemoryUnitOfWork  # noqa: E402

SECRET = "test-secret-test-secret-test-secret-123"


class World:
    """Everything a service-level test needs, wired to in-memory infrastructure."""

    def __init__(self):
        self.uow = MemoryUnitOfWork()
        self.hasher = FastHasher()
        self.tokens = TokenManager(SECRET)
        self.storage = FakeStorage()
        self.directions = FakeDirections()
        self.auth = AuthService(self.uow, self.hasher, self.tokens)
        self.profile = ProfileService(self.uow)
        self.verification = VerificationService(self.uow, self.storage)
        self.admin_svc = AdminService(self.uow, self.storage)
        self.estimates = EstimateService(self.uow, self.directions, require_cnic=True)
        self._n = 0

    def register(self, name="Ayesha Khan", mobile=None, password="Passw0rdX", email=None) -> dict:
        self._n += 1
        mobile = mobile or f"0300{1000000 + self._n:07d}"
        return self.auth.register(name, mobile, password, email)

    def login_as(self, mobile, password="Passw0rdX") -> CurrentUser:
        tokens = self.auth.login(mobile, password)
        return self.auth.authenticate(tokens["access_token"])

    def new_rider(self, name="Ayesha Khan") -> CurrentUser:
        user = self.register(name)
        return self.login_as(user["mobile_number"])

    def new_admin(self) -> CurrentUser:
        user = User(full_name="Admin One", mobile_number=f"+92399{9000000 + self._n:07d}",
                    password_hash=self.hasher.hash("Adm1nPass"))
        self._n += 1
        self.uow.users.add(user)
        self.uow.users.add_role(user.id, Role.ADMIN)
        self.uow.commit()
        return self.login_as(user.mobile_number, "Adm1nPass")


@pytest.fixture
def world() -> World:
    return World()
