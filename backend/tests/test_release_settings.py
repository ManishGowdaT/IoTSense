import asyncio
import unittest

import httpx
from fastapi import HTTPException
from pydantic import ValidationError
from unittest.mock import patch
from types import SimpleNamespace

from app.api import auth as auth_api
from app.core.config import Settings
from app.main import app


class ProductionSettingsTests(unittest.TestCase):
    def production_settings(self, **overrides):
        values = {
            "_env_file": None,
            "app_env": "production",
            "secure_cookies": True,
            "cors_origins": ["https://iot.example.com"],
            "allowed_hosts": ["iot.example.com"],
            "database_url": "postgresql+psycopg://iotsense:strong-secret@db:5432/iotsense",
            "rate_limit_store_url": "rediss://:strong-secret@redis.example.com:6380/0",
        }
        values.update(overrides)
        return Settings(**values)

    def test_secure_explicit_production_configuration_is_accepted(self):
        settings = self.production_settings()
        self.assertTrue(settings.secure_cookies)
        self.assertEqual(settings.allowed_hosts, ["iot.example.com"])

    def test_production_rejects_insecure_cookie_cors_hosts_and_example_db_secret(self):
        invalid = [
            {"secure_cookies": False},
            {"cors_origins": ["http://iot.example.com"]},
            {"cors_origins": ["https://*"]},
            {"allowed_hosts": []},
            {"allowed_hosts": ["*"]},
            {"database_url": "postgresql+psycopg://iotsense:iotsense@db:5432/iotsense"},
            {"database_url": "sqlite:///./iotsense.db"},
            {"rate_limit_store_url": None},
            {"rate_limit_store_url": "redis://:secret@redis.example.com:6379/0"},
            {"rate_limit_store_url": "rediss://:secret@localhost:6380/0"},
        ]
        for change in invalid:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.production_settings(**change)

    def test_shared_limiter_is_atomic_and_clears_after_success(self):
        class FakeRedis:
            def __init__(self):
                self.values = {}

            def eval(self, _script, _key_count, key, _window):
                self.values[key] = self.values.get(key, 0) + 1
                return self.values[key]

            def delete(self, key):
                self.values.pop(key, None)

        redis = FakeRedis()
        request = SimpleNamespace(client=SimpleNamespace(host="203.0.113.10"))
        with (
            patch.object(auth_api.settings, "app_env", "production"),
            patch.object(auth_api.settings, "login_rate_limit_attempts", 2),
            patch.object(auth_api, "_shared_rate_limit_client", return_value=redis),
        ):
            auth_api._check_login_limit(request, "person@example.com")
            auth_api._check_login_limit(request, "person@example.com")
            with self.assertRaises(HTTPException) as limited:
                auth_api._check_login_limit(request, "person@example.com")
            self.assertEqual(limited.exception.status_code, 429)
            auth_api._clear_login_limit(request, "person@example.com")
            auth_api._check_login_limit(request, "person@example.com")

    def test_shared_limiter_fails_closed_when_redis_is_unavailable(self):
        request = SimpleNamespace(client=SimpleNamespace(host="203.0.113.10"))
        with (
            patch.object(auth_api.settings, "app_env", "production"),
            patch.object(auth_api, "_shared_rate_limit_client", side_effect=OSError("offline")),
        ):
            with self.assertRaises(HTTPException) as unavailable:
                auth_api._check_login_limit(request, "person@example.com")
            self.assertEqual(unavailable.exception.status_code, 503)

    def test_api_responses_include_baseline_security_and_cache_headers(self):
        async def get_health():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                return await client.get("/api/v1/health")

        response = asyncio.run(get_health())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Cache-Control"], "no-store")


if __name__ == "__main__":
    unittest.main()
