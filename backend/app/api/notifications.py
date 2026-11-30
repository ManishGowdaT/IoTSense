from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, get_auth_context, require_csrf
from app.db.session import get_db
from app.models import AuditLog, Notification, NotificationPreference

# FastAPI query and dependency declarations intentionally use endpoint defaults.
# ruff: noqa: B008
router = APIRouter(prefix="/api/v1", tags=["Notifications"])


def _problem(code: int, key: str, title: str, detail: str) -> HTTPException:
    return HTTPException(code, detail={"code": key, "title": title, "detail": detail})


def _organization(auth: AuthContext) -> UUID:
    if auth.user.organization_id is None:
        raise _problem(
            403,
            "organization_required",
            "Organization required",
            "Personal preferences require an organization account.",
        )
    return auth.user.organization_id


class QuietHours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    start: str = Field(default="22:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Use a valid IANA timezone name.") from exc
        return value


class PreferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channels: list[Literal["in_app"]] = Field(default_factory=lambda: ["in_app"], max_length=1)
    event_preferences: dict[str, bool] = Field(
        default_factory=lambda: {"incidents": True}, max_length=16
    )
    quiet_hours: QuietHours = Field(default_factory=QuietHours)


def _preference_data(preference: NotificationPreference | None) -> dict:
    return {
        "channels": preference.channels if preference else ["in_app"],
        "event_preferences": preference.event_preferences if preference else {"incidents": True},
        "quiet_hours": preference.quiet_hours if preference else QuietHours().model_dump(),
        "delivery_note": (
            "In-app alerts are immediate; quiet hours apply only to future email delivery."
        ),
    }


def _audit(
    db: Session, auth: AuthContext, action: str, resource_type: str, resource_id: str
) -> None:
    db.add(
        AuditLog(
            id=uuid4(),
            organization_id=auth.user.organization_id,
            actor_user_id=auth.user.id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome="success",
            metadata_json={},
        )
    )


@router.get("/notifications")
def list_notifications(
    page: int = 1,
    page_size: int = 50,
    unread: bool = False,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise _problem(
            422,
            "invalid_pagination",
            "Invalid pagination",
            "Use page >= 1 and page_size from 1 to 200.",
        )
    query = select(Notification).where(
        Notification.user_id == auth.user.id,
        Notification.organization_id == _organization(auth),
    )
    count_query = (
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == auth.user.id,
            Notification.organization_id == _organization(auth),
        )
    )
    if unread:
        query, count_query = (
            query.where(Notification.read_at.is_(None)),
            count_query.where(Notification.read_at.is_(None)),
        )
    total = db.scalar(count_query) or 0
    items = list(
        db.scalars(
            query.order_by(Notification.created_at.desc(), Notification.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [
            {
                "id": item.id,
                "incident_id": item.incident_id,
                "title": item.title,
                "body": item.body,
                "created_at": item.created_at,
                "read_at": item.read_at,
            }
            for item in items
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == auth.user.id,
            Notification.organization_id == _organization(auth),
        )
    )
    if notification is None:
        raise _problem(
            404,
            "notification_not_found",
            "Notification not found",
            "The requested notification does not exist.",
        )
    if notification.read_at is None:
        notification.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(notification)
    return {"id": notification.id, "read_at": notification.read_at}


@router.get("/notifications/preferences")
def get_notification_preferences(
    auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> dict:
    preference = db.scalar(
        select(NotificationPreference).where(
            NotificationPreference.organization_id == _organization(auth),
            NotificationPreference.user_id == auth.user.id,
        )
    )
    return _preference_data(preference)


@router.put("/notifications/preferences")
def update_notification_preferences(
    payload: PreferenceRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    organization_id = _organization(auth)
    preference = db.scalar(
        select(NotificationPreference).where(
            NotificationPreference.organization_id == organization_id,
            NotificationPreference.user_id == auth.user.id,
        )
    )
    if preference is None:
        preference = NotificationPreference(
            id=uuid4(),
            organization_id=organization_id,
            user_id=auth.user.id,
            channels=payload.channels,
            event_preferences=payload.event_preferences,
            quiet_hours=payload.quiet_hours.model_dump(),
        )
        db.add(preference)
    else:
        preference.channels = payload.channels
        preference.event_preferences = payload.event_preferences
        preference.quiet_hours = payload.quiet_hours.model_dump()
    _audit(
        db, auth, "notification_preferences.update", "notification_preferences", str(preference.id)
    )
    db.commit()
    db.refresh(preference)
    return _preference_data(preference)
