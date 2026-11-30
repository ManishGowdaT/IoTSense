"""Verify assigned-worker authorization and competing transitions in the isolated workspace."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
import secrets
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    import httpx
    from pwdlib import PasswordHash
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.models import User

    configuration = json.loads((ROOT / "secrets/phase2-integration.json").read_text())
    engine = create_engine("postgresql+psycopg://phase2_operator:"
                           + configuration["database_password"] + "@127.0.0.1:55432/iotsense_phase2")
    accounts = []
    with Session(engine) as db:
        admin = db.scalar(select(User).where(User.email_normalized == configuration["login_email"]))
        for label in ("assigned", "other"):
            password = secrets.token_urlsafe(24)
            user = User(id=uuid4(), organization_id=admin.organization_id,
                        email_normalized=f"acceptance-{label}-{uuid4().hex[:8]}@example.com",
                        display_name=f"Acceptance {label} worker", role="maintenance_staff",
                        status="active", password_hash=PasswordHash.recommended().hash(password))
            db.add(user)
            accounts.append((str(user.id), user.email_normalized, password))
        db.commit()

    with httpx.Client(base_url="http://127.0.0.1:58000", timeout=10) as admin_client, \
            httpx.Client(base_url="http://127.0.0.1:58000", timeout=10) as worker, \
            httpx.Client(base_url="http://127.0.0.1:58000", timeout=10) as other:
        for client, email, password in (
            (admin_client, configuration["login_email"], configuration["login_password"]),
            (worker, accounts[0][1], accounts[0][2]), (other, accounts[1][1], accounts[1][2]),
        ):
            client.post("/api/v1/auth/login", json={"email": email, "password": password}).raise_for_status()
        room_response = admin_client.get("/api/v1/washrooms/live")
        room_response.raise_for_status()
        room = room_response.json()["items"][0]["washroom_id"]
        def csrf(client):
            return {"X-CSRF-Token": client.cookies["iotsense_csrf"]}
        task = admin_client.post("/api/v1/cleaning/tasks", headers=csrf(admin_client), json={
            "washroom_id": room, "title": "Assigned worker concurrency acceptance",
            "assignee_id": accounts[0][0]})
        task.raise_for_status()
        task_id = task.json()["id"]
        start_url = f"/api/v1/cleaning/tasks/{task_id}/start"
        assert other.post(start_url, headers=csrf(other)).status_code == 403
        assert worker.post(start_url).status_code == 403
        # Independent HTTP clients share the same authorized session cookie.
        cookies = dict(worker.cookies)
        headers = csrf(worker)
        def start(_):
            with httpx.Client(base_url="http://127.0.0.1:58000", cookies=cookies, timeout=10) as client:
                return client.post(start_url, headers=headers).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(start, range(2)))
        assert statuses == [200, 409], statuses
        worker.post(f"/api/v1/cleaning/tasks/{task_id}/complete", headers=headers,
                    json={"note": "Assigned worker acceptance"}).raise_for_status()
        persisted = admin_client.get(f"/api/v1/cleaning/tasks/{task_id}")
        persisted.raise_for_status()
        events = persisted.json()["events"]
        assert [event["event_type"] for event in events].count("started") == 1
        assert persisted.json()["status"] == "completed"
        assert len(events) == 3
        result = {"checked_at": datetime.now(UTC).isoformat(), "assigned_worker_lifecycle": True,
                  "other_worker_denied": True, "missing_csrf_denied": True,
                  "concurrent_start_statuses": statuses, "persisted_event_count": len(events)}
        (ROOT / "docs/operations/Phase-8-Worker-Results.json").write_text(json.dumps(result, indent=2))
        print("Assigned worker, CSRF, authorization and PostgreSQL concurrency checks passed")
    engine.dispose()


if __name__ == "__main__":
    main()
