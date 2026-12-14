"""WF-01 and profile/roles through the service layer (T-01, AC-AUTH-*, AC-PRF-01, AC-ROL-01)."""
from datetime import timedelta

import pytest

from app.core.clock import utcnow
from app.core.errors import AppError
from app.core.security import hash_refresh_token


def err(fn, *a, **kw) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a, **kw)
    return e.value


# ------------------------------------------------------------------ register (AC-AUTH-01, 02)
def test_register_creates_rider_with_hashed_password(world):
    data = world.register("Ayesha Khan", "0300-1234567", "Passw0rdX", "Ayesha@Example.com")
    assert data["mobile_number"] == "+923001234567"
    assert data["email"] == "ayesha@example.com"
    assert data["roles"] == ["rider"] and data["status"] == "ACTIVE"
    stored = world.uow.users.get_by_mobile("+923001234567")
    assert stored.password_hash != "Passw0rdX" and "Passw0rdX" not in stored.password_hash
    assert world.hasher.verify("Passw0rdX", stored.password_hash)


def test_register_duplicate_mobile_and_email_409(world):
    world.register("Ayesha Khan", "03001234567", email="a@x.com")
    e = err(world.register, "Other Person", "+923001234567")
    assert (e.status_code, e.code) == (409, "DUPLICATE_RESOURCE")
    e = err(world.register, "Other Person", "03001234599", email="A@X.COM")
    assert e.status_code == 409


def test_register_reports_every_invalid_field(world):
    e = err(world.register, "A", "12345", "abc123", "bad")
    assert e.status_code == 422 and e.code == "VALIDATION_ERROR"
    assert {d.field for d in e.details} == {"full_name", "mobile_number", "password", "email"}


def test_register_short_password_names_field(world):  # AC-AUTH-02
    e = err(world.register, "Ayesha Khan", "03001234567", "abc123")
    assert e.status_code == 422 and [d.field for d in e.details] == ["password"]


# ------------------------------------------------------------------ login (AC-AUTH-04)
def test_login_returns_tokens_and_user(world):
    world.register("Ayesha Khan", "03001234567")
    out = world.auth.login("03001234567", "Passw0rdX")
    assert out["token_type"] == "Bearer" and out["expires_in"] == 900
    assert out["access_token"] and out["refresh_token"]
    assert out["user"]["roles"] == ["rider"]
    # only the hash of the refresh token is stored
    assert world.uow.tokens.get_by_hash(hash_refresh_token(out["refresh_token"])) is not None
    assert all(t.token_hash != out["refresh_token"] for t in world.uow.tokens.rows.values())
    assert world.uow.users.get_by_mobile("+923001234567").last_login_at is not None


def test_login_failures_are_generic(world):
    world.register("Ayesha Khan", "03001234567")
    e1 = err(world.auth.login, "03001234567", "WrongPass1")
    e2 = err(world.auth.login, "03009999999", "Passw0rdX")
    assert (e1.status_code, e1.code, e1.message) == (e2.status_code, e2.code, e2.message) == \
           (401, "AUTH_INVALID_CREDENTIALS", "Mobile number or password is incorrect.")


def test_suspended_account_cannot_login_or_refresh_or_use_tokens(world):  # FR-AUTH-08
    world.register("Ayesha Khan", "03001234567")
    tokens = world.auth.login("03001234567", "Passw0rdX")
    user = world.uow.users.get_by_mobile("+923001234567")
    user.status = "SUSPENDED"
    for fn, args in [(world.auth.login, ("03001234567", "Passw0rdX")),
                     (world.auth.refresh, (tokens["refresh_token"],)),
                     (world.auth.authenticate, (tokens["access_token"],))]:
        e = err(fn, *args)
        assert (e.status_code, e.code) == (403, "ACCOUNT_SUSPENDED")


# ------------------------------------------------------------------ refresh / logout (AC-AUTH-05)
def test_refresh_rotates_and_reuse_revokes_everything(world):
    world.register("Ayesha Khan", "03001234567")
    first = world.auth.login("03001234567", "Passw0rdX")
    other_device = world.auth.login("03001234567", "Passw0rdX")
    second = world.auth.refresh(first["refresh_token"])
    assert second["refresh_token"] != first["refresh_token"] and "user" not in second
    old = world.uow.tokens.get_by_hash(hash_refresh_token(first["refresh_token"]))
    new = world.uow.tokens.get_by_hash(hash_refresh_token(second["refresh_token"]))
    assert old.revoked_at is not None and old.replaced_by == new.id

    e = err(world.auth.refresh, first["refresh_token"])          # reuse → theft suspected
    assert (e.status_code, e.code) == (401, "TOKEN_INVALID")
    assert all(t.revoked_at is not None for t in world.uow.tokens.rows.values())
    assert err(world.auth.refresh, second["refresh_token"]).status_code == 401
    assert err(world.auth.refresh, other_device["refresh_token"]).status_code == 401


def test_refresh_expired_and_unknown(world):
    world.register("Ayesha Khan", "03001234567")
    t = world.auth.login("03001234567", "Passw0rdX")
    world.uow.tokens.get_by_hash(hash_refresh_token(t["refresh_token"])).expires_at = utcnow() - timedelta(seconds=1)
    assert err(world.auth.refresh, t["refresh_token"]).code == "TOKEN_EXPIRED"
    assert err(world.auth.refresh, "made-up").code == "TOKEN_INVALID"
    assert err(world.auth.refresh, None).status_code == 401


def test_logout_revokes_presented_refresh_token(world):
    world.register("Ayesha Khan", "03001234567")
    t = world.auth.login("03001234567", "Passw0rdX")
    me = world.auth.authenticate(t["access_token"])
    world.auth.logout(me, t["refresh_token"])
    assert err(world.auth.refresh, t["refresh_token"]).status_code == 401
    world.auth.logout(me, "unknown-token")  # idempotent, no error


def test_logout_cannot_revoke_someone_elses_token(world):
    a = world.new_rider("Ayesha Khan")
    world.register("Bilal Ahmed", "03111111111")
    bt = world.auth.login("03111111111", "Passw0rdX")
    world.auth.logout(a, bt["refresh_token"])
    assert world.auth.refresh(bt["refresh_token"])["access_token"]


def test_authenticate_reads_roles_from_database(world):
    me = world.new_rider()
    assert me.roles == ["rider"]
    token = world.auth.login(me.user.mobile_number, "Passw0rdX")["access_token"]
    world.profile.apply_for_driver(me)
    assert sorted(world.auth.authenticate(token).roles) == ["driver", "rider"]  # not the stale token roles


# ------------------------------------------------------------------ profile (AC-PRF-01, FR-PRF-05)
def test_get_and_update_profile(world):
    me = world.new_rider()
    data = world.profile.get_me(me)
    assert data["cnic_status"] == "NOT_SUBMITTED" and data["driver"] is None and data["photo_url"] is None
    updated = world.profile.update_me(me, full_name="Ayesha  Bibi", email="ayesha@x.com")
    assert updated["full_name"] == "Ayesha Bibi" and updated["email"] == "ayesha@x.com"
    assert world.profile.get_me(me)["email"] == "ayesha@x.com"
    assert world.profile.update_me(me, email=None)["email"] is None


def test_update_profile_validation_and_duplicate_email(world):
    world.register("Bilal Ahmed", "03111111111", email="taken@x.com")
    me = world.new_rider()
    assert err(world.profile.update_me, me, full_name="X").status_code == 422
    assert err(world.profile.update_me, me, email="TAKEN@x.com").status_code == 409


# ------------------------------------------------------------------ roles (AC-ROL-01, FR-ROL-06)
def test_apply_for_driver(world):
    me = world.new_rider()
    out = world.profile.apply_for_driver(me)
    assert out == {"roles": ["rider", "driver"], "driver_status": "NOT_SUBMITTED"}
    data = world.profile.get_me(me)
    assert data["driver"] == {"status": "NOT_SUBMITTED", "is_available": False, "vehicle": None}
    assert err(world.profile.apply_for_driver, me).status_code == 409


def test_admin_cannot_become_driver(world):
    admin = world.new_admin()
    assert err(world.profile.apply_for_driver, admin).status_code == 403
