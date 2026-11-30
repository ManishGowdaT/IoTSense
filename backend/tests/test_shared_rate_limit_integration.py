import os
import hashlib
from uuid import uuid4
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.api import auth as auth_api

try:
    from redis import Redis
except (
    ImportError
):  # The Redis integration runs in CI, where the production dependency is installed.
    Redis = None


class SharedRateLimitIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(
        os.getenv("IOTSENSE_TEST_REDIS_URL") and Redis, "CI Redis service is not configured"
    )
    def test_shared_counter_blocks_attempts_and_success_clears_the_key(self):
        redis = Redis.from_url(os.environ["IOTSENSE_TEST_REDIS_URL"])
        request = SimpleNamespace(client=SimpleNamespace(host="198.51.100.24"))
        email = f"integration-{uuid4().hex}@example.com"
        key = "iotsense:login:" + hashlib.sha256(f"198.51.100.24:{email}".encode()).hexdigest()
        try:
            with (
                patch.object(auth_api.settings, "app_env", "production"),
                patch.object(auth_api.settings, "login_rate_limit_attempts", 2),
                patch.object(auth_api, "_shared_rate_limit_client", return_value=redis),
            ):
                auth_api._check_login_limit(request, email)
                auth_api._check_login_limit(request, email)
                with self.assertRaises(HTTPException) as limited:
                    auth_api._check_login_limit(request, email)
                self.assertEqual(limited.exception.status_code, 429)
                auth_api._clear_login_limit(request, email)
                auth_api._check_login_limit(request, email)
        finally:
            redis.delete(key)
            redis.close()


if __name__ == "__main__":
    unittest.main()
