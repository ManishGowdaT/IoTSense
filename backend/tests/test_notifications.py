import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.auth import AuthContext
from app.api.notifications import (
    PreferenceRequest,
    get_notification_preferences,
    list_notifications,
    mark_notification_read,
    update_notification_preferences,
)
from app.db.base import Base
from app.models import Facility, Notification, Organization, User, UserSession, Washroom


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        organization = Organization(id=uuid4(), name="Org", status="active")
        facility = Facility(
            id=uuid4(),
            organization_id=organization.id,
            name="Facility",
            timezone="UTC",
            status="active",
        )
        room = Washroom(
            id=uuid4(),
            facility_id=facility.id,
            name="Washroom",
            status="active",
            capability_state="unverified",
        )
        self.user = User(
            id=uuid4(),
            organization_id=organization.id,
            email_normalized="user@example.com",
            display_name="User",
            role="facility_admin",
            status="active",
        )
        self.db.add_all([organization, facility, room, self.user])
        self.db.commit()
        session = UserSession(
            id=uuid4(),
            user_id=self.user.id,
            token_hash="token",
            csrf_token_hash="csrf",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        self.auth = AuthContext(self.user, session)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_preference_update_and_notification_read_are_persistent(self):
        default = get_notification_preferences(self.auth, self.db)
        self.assertEqual(default["channels"], ["in_app"])
        saved = update_notification_preferences(
            PreferenceRequest(event_preferences={"incidents": False}), self.auth, self.db
        )
        self.assertFalse(saved["event_preferences"]["incidents"])
        self.assertFalse(
            get_notification_preferences(self.auth, self.db)["event_preferences"]["incidents"]
        )

        notice = Notification(
            id=uuid4(),
            organization_id=self.user.organization_id,
            user_id=self.user.id,
            event_key="incident:sample",
            title="Incident opened",
            body="A new incident was recorded.",
        )
        self.db.add(notice)
        self.db.commit()
        page = list_notifications(1, 50, True, self.auth, self.db)
        self.assertEqual(page["total"], 1)
        read = mark_notification_read(notice.id, self.auth, self.db)
        self.assertIsNotNone(read["read_at"])
        self.assertEqual(list_notifications(1, 50, True, self.auth, self.db)["total"], 0)

    def test_other_user_cannot_read_notification(self):
        notice = Notification(
            id=uuid4(),
            organization_id=self.user.organization_id,
            user_id=self.user.id,
            event_key="incident:private",
            title="Private",
            body="User-specific.",
        )
        self.db.add(notice)
        self.db.commit()
        other = User(
            id=uuid4(),
            organization_id=self.user.organization_id,
            email_normalized="other@example.com",
            display_name="Other",
            role="viewer",
            status="active",
        )
        self.db.add(other)
        self.db.commit()
        other_auth = AuthContext(
            other,
            UserSession(
                id=uuid4(),
                user_id=other.id,
                token_hash="other-token",
                csrf_token_hash="other-csrf",
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            ),
        )
        with self.assertRaises(HTTPException) as hidden:
            mark_notification_read(notice.id, other_auth, self.db)
        self.assertEqual(hidden.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
