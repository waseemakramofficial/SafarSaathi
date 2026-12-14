"""SQLAlchemy implementations of the repository protocols (app/repositories/base.py).

Every write flushes immediately so statements reach PostgreSQL in the order the
service issued them (e.g. 'old document is_latest=false' before 'insert new latest'),
which keeps the partial unique indexes and foreign keys satisfied.
"""
from __future__ import annotations

import uuid
from dataclasses import fields
from datetime import datetime

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.domain.entities import (AuditLog, DriverProfile, EmergencyContact, FareConfig, Rating, RefreshToken,
                                 Ride, RideOffer, RideStatusChange, SosEvent, User, VerificationDocument, Vehicle)
from app.domain.enums import DocumentStatus, DocumentType, DriverStatus, OfferStatus, Role, RideStatus
from app.repositories.sql.models import (AppSettingRow, AuditLogRow, DocumentRow, DriverProfileRow,
                                         EmergencyContactRow, FareConfigRow, RatingRow, RefreshTokenRow,
                                         RideOfferRow, RideRow, RideStatusHistoryRow, SosEventRow, UserRoleRow,
                                         UserRow, VehicleRow)


def _to_entity(cls, row):
    return None if row is None else cls(**{f.name: getattr(row, f.name) for f in fields(cls)})


def _to_row(model, entity):
    return model(**{f.name: getattr(entity, f.name) for f in fields(entity)})


def _copy_into(row, entity) -> None:
    for f in fields(entity):
        setattr(row, f.name, getattr(entity, f.name))


class _Repo:
    def __init__(self, session: Session):
        self.s = session


class SqlUserRepository(_Repo):
    def get(self, user_id):
        return _to_entity(User, self.s.get(UserRow, user_id))

    def get_by_mobile(self, mobile_number):
        return _to_entity(User, self.s.scalars(select(UserRow).where(UserRow.mobile_number == mobile_number)).first())

    def email_taken(self, email_lower, exclude_user_id=None):
        q = select(func.count()).select_from(UserRow).where(func.lower(UserRow.email) == email_lower)
        if exclude_user_id is not None:
            q = q.where(UserRow.id != exclude_user_id)
        return self.s.scalar(q) > 0

    def add(self, user):
        self.s.add(_to_row(UserRow, user))
        self.s.flush()

    def update(self, user):
        _copy_into(self.s.get(UserRow, user.id), user)
        self.s.flush()

    def roles_of(self, user_id):
        names = {v: k for k, v in Role.IDS.items()}
        ids = self.s.scalars(select(UserRoleRow.role_id).where(UserRoleRow.user_id == user_id)).all()
        return [names[i] for i in ids if i in names]

    def add_role(self, user_id, role):
        self.s.add(UserRoleRow(user_id=user_id, role_id=Role.IDS[role], assigned_at=utcnow()))
        self.s.flush()

    def count(self):
        return self.s.scalar(select(func.count()).select_from(UserRow))

    def count_with_role(self, role):
        return self.s.scalar(select(func.count()).select_from(UserRoleRow).where(UserRoleRow.role_id == Role.IDS[role]))

    def search(self, q, role, status, offset, limit):
        query = select(UserRow)
        if q:
            like = f"%{q.replace('%', '').replace('_', '')}%"
            query = query.where(or_(UserRow.full_name.ilike(like), UserRow.mobile_number.like(like)))
        if role:
            query = query.where(exists().where(UserRoleRow.user_id == UserRow.id,
                                               UserRoleRow.role_id == Role.IDS[role]))
        if status:
            query = query.where(UserRow.status == status)
        total = self.s.scalar(select(func.count()).select_from(query.subquery()))
        rows = self.s.scalars(query.order_by(UserRow.created_at.desc(), UserRow.id).offset(offset).limit(limit)).all()
        return [_to_entity(User, r) for r in rows], total


class SqlRefreshTokenRepository(_Repo):
    def add(self, token):
        self.s.add(_to_row(RefreshTokenRow, token))
        self.s.flush()

    def get_by_hash(self, token_hash):
        return _to_entity(RefreshToken, self.s.scalars(
            select(RefreshTokenRow).where(RefreshTokenRow.token_hash == token_hash)).first())

    def update(self, token):
        _copy_into(self.s.get(RefreshTokenRow, token.id), token)
        self.s.flush()

    def revoke_all(self, user_id, at: datetime):
        self.s.execute(update(RefreshTokenRow)
                       .where(RefreshTokenRow.user_id == user_id, RefreshTokenRow.revoked_at.is_(None))
                       .values(revoked_at=at)
                       .execution_options(synchronize_session="fetch"))
        self.s.flush()


class SqlDriverRepository(_Repo):
    def get_profile(self, user_id):
        return _to_entity(DriverProfile, self.s.get(DriverProfileRow, user_id))

    def add_profile(self, profile):
        self.s.add(_to_row(DriverProfileRow, profile))
        self.s.flush()

    def update_profile(self, profile):
        _copy_into(self.s.get(DriverProfileRow, profile.user_id), profile)
        self.s.flush()

    def count_by_status(self, status):
        return self.s.scalar(select(func.count()).select_from(DriverProfileRow).where(DriverProfileRow.status == status))

    def get_active_vehicle(self, driver_id):
        return _to_entity(Vehicle, self.s.scalars(
            select(VehicleRow).where(VehicleRow.driver_id == driver_id, VehicleRow.is_active.is_(True))).first())

    def get_vehicle(self, vehicle_id):
        return _to_entity(Vehicle, self.s.get(VehicleRow, vehicle_id)) if vehicle_id else None

    def active_registration_exists(self, registration_number):
        return self.s.scalar(select(func.count()).select_from(VehicleRow).where(
            VehicleRow.registration_number == registration_number, VehicleRow.is_active.is_(True))) > 0

    def add_vehicle(self, vehicle):
        self.s.add(_to_row(VehicleRow, vehicle))
        self.s.flush()

    def assignable_candidates(self, ride_id, rider_id, fresh_since):
        P = DriverProfileRow
        busy = exists().where(RideRow.driver_id == P.user_id, RideRow.status.in_(RideStatus.DRIVER_ACTIVE))
        pending = exists().where(RideOfferRow.driver_id == P.user_id, RideOfferRow.status == OfferStatus.PENDING)
        offered = exists().where(RideOfferRow.driver_id == P.user_id, RideOfferRow.ride_id == ride_id)
        active_user = exists().where(UserRow.id == P.user_id, UserRow.status == "ACTIVE")
        rows = self.s.scalars(select(P).where(
            P.is_available.is_(True), P.status == DriverStatus.VERIFIED, P.last_location_at >= fresh_since,
            P.user_id != rider_id, ~busy, ~pending, ~offered, active_user)).all()
        return [_to_entity(DriverProfile, r) for r in rows]

    def count_available(self):
        return self.s.scalar(select(func.count()).select_from(DriverProfileRow)
                             .where(DriverProfileRow.is_available.is_(True)))


class SqlDocumentRepository(_Repo):
    def add(self, doc):
        self.s.add(_to_row(DocumentRow, doc))
        self.s.flush()

    def get(self, doc_id):
        return _to_entity(VerificationDocument, self.s.get(DocumentRow, doc_id))

    def update(self, doc):
        _copy_into(self.s.get(DocumentRow, doc.id), doc)
        self.s.flush()

    def latest(self, user_id, document_type, vehicle_id=None):
        q = select(DocumentRow).where(DocumentRow.user_id == user_id, DocumentRow.document_type == document_type,
                                      DocumentRow.is_latest.is_(True))
        if document_type == DocumentType.VEHICLE_REGISTRATION:
            q = q.where(DocumentRow.vehicle_id == vehicle_id)
        return _to_entity(VerificationDocument, self.s.scalars(q).first())

    def cnic_in_use(self, cnic_number, exclude_user_id):
        return self.s.scalar(select(func.count()).select_from(DocumentRow).where(
            DocumentRow.document_type == DocumentType.CNIC,
            DocumentRow.document_number == cnic_number,
            DocumentRow.is_latest.is_(True),
            DocumentRow.status.in_([DocumentStatus.PENDING, DocumentStatus.APPROVED]),
            DocumentRow.user_id != exclude_user_id)) > 0

    def latest_for_user(self, user_id):
        rows = self.s.scalars(select(DocumentRow).where(DocumentRow.user_id == user_id,
                                                        DocumentRow.is_latest.is_(True))).all()
        return [_to_entity(VerificationDocument, r) for r in rows]

    def queue(self, status, document_type, offset, limit):
        q = select(DocumentRow)
        if status is not None:
            q = q.where(DocumentRow.status == status)
        if document_type is not None:
            q = q.where(DocumentRow.document_type == document_type)
        total = self.s.scalar(select(func.count()).select_from(q.subquery()))
        rows = self.s.scalars(q.order_by(DocumentRow.submitted_at.asc(), DocumentRow.id.asc())
                              .offset(offset).limit(limit)).all()
        return [_to_entity(VerificationDocument, r) for r in rows], total

    def count_pending(self):
        return self.s.scalar(select(func.count()).select_from(DocumentRow).where(
            DocumentRow.status == DocumentStatus.PENDING, DocumentRow.is_latest.is_(True)))

    def all_for_user(self, user_id):
        rows = self.s.scalars(select(DocumentRow).where(DocumentRow.user_id == user_id)
                              .order_by(DocumentRow.submitted_at.desc())).all()
        return [_to_entity(VerificationDocument, r) for r in rows]


class SqlFareRepository(_Repo):
    def active(self):
        return _to_entity(FareConfig, self.s.scalars(select(FareConfigRow).where(FareConfigRow.is_active.is_(True))).first())

    def replace_active(self, config):
        self.s.execute(update(FareConfigRow).where(FareConfigRow.is_active.is_(True)).values(is_active=False)
                       .execution_options(synchronize_session="fetch"))
        self.s.flush()  # old row inactive before the new active row (partial unique index)
        row = FareConfigRow(base_fare=config.base_fare, per_km_rate=config.per_km_rate,
                            per_minute_rate=config.per_minute_rate, minimum_fare=config.minimum_fare,
                            currency=config.currency, is_active=True, created_by=config.created_by,
                            created_at=config.created_at)
        self.s.add(row)
        self.s.flush()
        return _to_entity(FareConfig, row)

    def recent(self, limit):
        rows = self.s.scalars(select(FareConfigRow).order_by(FareConfigRow.created_at.desc(), FareConfigRow.id.desc())
                              .limit(limit)).all()
        return [_to_entity(FareConfig, r) for r in rows]


class SqlSettingsRepository(_Repo):
    def get(self, key):
        row = self.s.get(AppSettingRow, key)
        return row.value if row else None

    def all(self):
        return {r.key: r.value for r in self.s.scalars(select(AppSettingRow)).all()}

    def set(self, key, value, updated_by):
        row = self.s.get(AppSettingRow, key)
        if row is None:
            self.s.add(AppSettingRow(key=key, value=value, updated_by=updated_by, updated_at=utcnow()))
        else:
            row.value, row.updated_by, row.updated_at = value, updated_by, utcnow()
        self.s.flush()


class SqlAuditRepository(_Repo):
    def add(self, entry: AuditLog):
        # id is GENERATED ALWAYS: never send it
        self.s.add(AuditLogRow(admin_id=entry.admin_id, action=entry.action, target_type=entry.target_type,
                               target_id=entry.target_id, details=entry.details, created_at=entry.created_at))
        self.s.flush()

    def page(self, offset, limit):
        total = self.s.scalar(select(func.count()).select_from(AuditLogRow))
        rows = self.s.scalars(select(AuditLogRow).order_by(AuditLogRow.created_at.desc(), AuditLogRow.id.desc())
                              .offset(offset).limit(limit)).all()
        return [_to_entity(AuditLog, r) for r in rows], total


class SqlRideRepository(_Repo):
    def add(self, ride):
        self.s.add(_to_row(RideRow, ride))
        self.s.flush()

    def get(self, ride_id):
        row = self.s.get(RideRow, ride_id, populate_existing=True)
        return _to_entity(Ride, row)

    def try_transition(self, ride_id, from_statuses, changes):
        """Guarded update: succeeds only if the ride is still in one of from_statuses (race-safe)."""
        result = self.s.execute(update(RideRow).where(RideRow.id == ride_id, RideRow.status.in_(list(from_statuses)))
                                .values(**changes).execution_options(synchronize_session="fetch"))
        self.s.flush()
        return result.rowcount == 1

    def active_for_rider(self, rider_id):
        return _to_entity(Ride, self.s.scalars(select(RideRow).where(
            RideRow.rider_id == rider_id, RideRow.status.in_(RideStatus.ACTIVE))).first())

    def active_for_driver(self, driver_id):
        return _to_entity(Ride, self.s.scalars(select(RideRow).where(
            RideRow.driver_id == driver_id, RideRow.status.in_(RideStatus.DRIVER_ACTIVE))).first())

    @staticmethod
    def _filtered(query, status, since, until):
        if status:
            query = query.where(RideRow.status == status)
        if since is not None:
            query = query.where(RideRow.requested_at >= since)
        if until is not None:
            query = query.where(RideRow.requested_at < until)
        return query

    def _paged(self, query, offset, limit):
        total = self.s.scalar(select(func.count()).select_from(query.subquery()))
        rows = self.s.scalars(query.order_by(RideRow.requested_at.desc(), RideRow.id).offset(offset).limit(limit)).all()
        return [_to_entity(Ride, r) for r in rows], total

    def history(self, user_id, as_role, status, since, until, offset, limit):
        owner = RideRow.rider_id if as_role == Role.RIDER else RideRow.driver_id
        return self._paged(self._filtered(select(RideRow).where(owner == user_id), status, since, until), offset, limit)

    def page(self, status, since, until, offset, limit):
        return self._paged(self._filtered(select(RideRow), status, since, until), offset, limit)

    def since(self, since):
        return [_to_entity(Ride, r) for r in self.s.scalars(select(RideRow).where(RideRow.requested_at >= since)).all()]

    def count_since(self, since):
        return self.s.scalar(select(func.count()).select_from(RideRow).where(RideRow.requested_at >= since))

    def count_by_status(self):
        rows = self.s.execute(select(RideRow.status, func.count()).group_by(RideRow.status)).all()
        return {status: count for status, count in rows}


class SqlOfferRepository(_Repo):
    def add(self, offer):
        self.s.add(_to_row(RideOfferRow, offer))
        self.s.flush()

    def get(self, offer_id):
        return _to_entity(RideOffer, self.s.get(RideOfferRow, offer_id, populate_existing=True))

    def try_close(self, offer_id, to_status, at, unexpired_at=None):
        q = update(RideOfferRow).where(RideOfferRow.id == offer_id, RideOfferRow.status == OfferStatus.PENDING)
        if unexpired_at is not None:
            q = q.where(RideOfferRow.expires_at > unexpired_at)
        result = self.s.execute(q.values(status=to_status, responded_at=at)
                                .execution_options(synchronize_session="fetch"))
        self.s.flush()
        return result.rowcount == 1

    def pending_for_ride(self, ride_id):
        return _to_entity(RideOffer, self.s.scalars(select(RideOfferRow).where(
            RideOfferRow.ride_id == ride_id, RideOfferRow.status == OfferStatus.PENDING)).first())

    def pending_for_driver(self, driver_id):
        return _to_entity(RideOffer, self.s.scalars(select(RideOfferRow).where(
            RideOfferRow.driver_id == driver_id, RideOfferRow.status == OfferStatus.PENDING)).first())

    def count_for_ride(self, ride_id):
        return self.s.scalar(select(func.count()).select_from(RideOfferRow).where(RideOfferRow.ride_id == ride_id))

    def for_ride(self, ride_id):
        rows = self.s.scalars(select(RideOfferRow).where(RideOfferRow.ride_id == ride_id)
                              .order_by(RideOfferRow.sequence_no)).all()
        return [_to_entity(RideOffer, r) for r in rows]


class SqlRideHistoryRepository(_Repo):
    def add(self, change):
        self.s.add(RideStatusHistoryRow(ride_id=change.ride_id, from_status=change.from_status,
                                        to_status=change.to_status, changed_by=change.changed_by,
                                        changed_at=change.changed_at))
        self.s.flush()

    def for_ride(self, ride_id):
        rows = self.s.scalars(select(RideStatusHistoryRow).where(RideStatusHistoryRow.ride_id == ride_id)
                              .order_by(RideStatusHistoryRow.changed_at, RideStatusHistoryRow.id)).all()
        return [_to_entity(RideStatusChange, r) for r in rows]


class SqlRatingRepository(_Repo):
    def add(self, rating):
        self.s.add(_to_row(RatingRow, rating))
        self.s.flush()

    def get(self, ride_id, rater_id):
        return _to_entity(Rating, self.s.scalars(select(RatingRow).where(
            RatingRow.ride_id == ride_id, RatingRow.rater_id == rater_id)).first())

    def summary_for(self, user_id):
        avg, count = self.s.execute(select(func.avg(RatingRow.stars), func.count())
                                    .where(RatingRow.ratee_id == user_id)).one()
        return (round(float(avg), 2) if avg is not None else None), count


class SqlContactRepository(_Repo):
    def for_user(self, user_id):
        rows = self.s.scalars(select(EmergencyContactRow).where(EmergencyContactRow.user_id == user_id)
                              .order_by(EmergencyContactRow.created_at)).all()
        return [_to_entity(EmergencyContact, r) for r in rows]

    def add(self, contact):
        self.s.add(_to_row(EmergencyContactRow, contact))
        self.s.flush()

    def get(self, contact_id):
        return _to_entity(EmergencyContact, self.s.get(EmergencyContactRow, contact_id))

    def delete(self, contact_id):
        row = self.s.get(EmergencyContactRow, contact_id)
        if row is not None:
            self.s.delete(row)
            self.s.flush()


class SqlSosRepository(_Repo):
    def add(self, event):
        self.s.add(_to_row(SosEventRow, event))
        self.s.flush()

    def get(self, sos_id):
        return _to_entity(SosEvent, self.s.get(SosEventRow, sos_id))

    def update(self, event):
        _copy_into(self.s.get(SosEventRow, event.id), event)
        self.s.flush()

    def page(self, status, offset, limit):
        q = select(SosEventRow)
        if status:
            q = q.where(SosEventRow.status == status)
        total = self.s.scalar(select(func.count()).select_from(q.subquery()))
        rows = self.s.scalars(q.order_by(SosEventRow.created_at.desc()).offset(offset).limit(limit)).all()
        return [_to_entity(SosEvent, r) for r in rows], total

    def count_open(self):
        return self.s.scalar(select(func.count()).select_from(SosEventRow).where(SosEventRow.status == "OPEN"))


class SqlUnitOfWork:
    def __init__(self, session: Session):
        self.session = session
        self.users = SqlUserRepository(session)
        self.tokens = SqlRefreshTokenRepository(session)
        self.drivers = SqlDriverRepository(session)
        self.documents = SqlDocumentRepository(session)
        self.fares = SqlFareRepository(session)
        self.settings = SqlSettingsRepository(session)
        self.audit = SqlAuditRepository(session)
        self.rides = SqlRideRepository(session)
        self.offers = SqlOfferRepository(session)
        self.ride_history = SqlRideHistoryRepository(session)
        self.ratings = SqlRatingRepository(session)
        self.contacts = SqlContactRepository(session)
        self.sos = SqlSosRepository(session)

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def close(self) -> None:
        self.session.close()


def make_uuid(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
