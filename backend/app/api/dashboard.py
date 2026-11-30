from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, get_auth_context
from app.api.washrooms import live_washrooms
from app.db.session import get_db
from app.models import Facility, Incident, Washroom

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def dashboard_summary(db: Session, auth: AuthContext, facility_id: UUID | None = None) -> dict[str, Any]:
    snapshot = live_washrooms(db, auth, facility_id)
    rooms = snapshot["items"]
    alert_query = (
        select(Incident.washroom_id, func.count(Incident.id))
        .join(Washroom, Washroom.id == Incident.washroom_id)
        .join(Facility, Facility.id == Washroom.facility_id)
        .where(
            Incident.status.in_(("open", "acknowledged")),
            Incident.source_mode == "live_hardware",
            Washroom.status == "active",
        )
        .group_by(Incident.washroom_id)
    )
    if auth.user.role != "super_admin":
        alert_query = alert_query.where(Facility.organization_id == auth.user.organization_id)
    if facility_id is not None:
        alert_query = alert_query.where(Facility.id == facility_id)
    active_alerts = {str(room_id): count for room_id, count in db.execute(alert_query)}

    now = datetime.now(UTC)
    has_any_reading = False
    fresh_sources: set[str] = set()
    summaries: list[dict[str, Any]] = []
    for room in rooms:
        latest = room["latest"]
        fresh = False
        if latest:
            has_any_reading = True
            age_seconds = (now - _utc(latest["received_at"])).total_seconds()
            fresh = 0 <= age_seconds <= 300
            if fresh:
                fresh_sources.add(latest["source_mode"])
        score = room["hygiene_score"]
        device_online = any(
            device["status"] == "online"
            and device["last_seen_at"] is not None
            and 0 <= (now - _utc(device["last_seen_at"])).total_seconds() <= 30
            for device in room["devices"]
        )
        device_reporting = any(
            device["status"] in {"online", "degraded"}
            and device["last_seen_at"] is not None
            and 0 <= (now - _utc(device["last_seen_at"])).total_seconds() <= 30
            for device in room["devices"]
        )
        device_statuses = {device["status"] for device in room["devices"]}
        summaries.append({
            "id": room["washroom_id"],
            "name": room["name"],
            "facility_id": room["facility"]["id"],
            "facility_name": room["facility"]["name"],
            "status": score["classification"] if score and score["classification"] in {"clean", "moderate", "dirty", "cleaning", "offline", "unknown"} else "unknown",
            "score": score,
            "last_telemetry_at": latest["received_at"] if latest else None,
            "active_alert_count": active_alerts.get(room["washroom_id"], 0),
            "device_online": device_online,
            "device_reporting": device_reporting,
            "device_status": "degraded" if "degraded" in device_statuses else "online" if device_online else "offline" if device_statuses else "not_configured",
        })

    if not has_any_reading:
        source_state = "unavailable"
    elif not fresh_sources:
        source_state = "stale"
    elif len(fresh_sources) > 1:
        source_state = "mixed"
    else:
        source_state = next(iter(fresh_sources))
    return {
        "generated_at": now,
        "source_state": source_state,
        "washroom_count": len(summaries),
        "active_alert_count": sum(active_alerts.values()),
        "washrooms": summaries,
    }


@router.get("")
def get_dashboard_summary(
    facility_id: UUID | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return dashboard_summary(db, auth, facility_id)
