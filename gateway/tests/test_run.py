import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from gateway import run
from gateway.outbox import TelemetryOutbox


class GatewayRunnerTests(unittest.TestCase):
    def valid_environment(self):
        return {
            "IOTSENSE_API_URL": "http://127.0.0.1:8000",
            "IOTSENSE_SERIAL_PORT": "COM13",
            "IOTSENSE_FIRMWARE_VERSION": "0.2.0",
            "IOTSENSE_DEVICE_KEY": "x" * 48,
            "IOTSENSE_OUTBOX_PATH": str(Path.cwd() / "gateway-test.sqlite3"),
        }

    def test_local_http_is_allowed_but_remote_http_is_rejected(self):
        with patch.dict(os.environ, self.valid_environment(), clear=True):
            self.assertEqual(run._configuration()[0], "http://127.0.0.1:8000")
        env = self.valid_environment() | {"IOTSENSE_API_URL": "http://api.example.com"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                run._configuration()
        env["IOTSENSE_API_URL"] = "https://api.example.com"
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(run._configuration()[0], "https://api.example.com")

    def test_configuration_rejects_url_path_and_short_credential(self):
        for unsafe_url in (
            "http://localhost:8000/api/v1",
            "http://user:password@localhost:8000",
            "http://localhost:8000?token=secret",
            "http://localhost:8000#fragment",
        ):
            env = self.valid_environment() | {"IOTSENSE_API_URL": unsafe_url}
            with patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(ValueError, "origin"):
                    run._configuration()
        env = self.valid_environment() | {"IOTSENSE_DEVICE_KEY": "short"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, "device key"):
                run._configuration()

    def test_first_run_sequence_sync_uses_api_high_water_and_later_run_skips_network(self):
        outbox = TelemetryOutbox(Path(self.temp_dir.name) / "gateway.sqlite3")
        with patch.object(run, "_request_json", return_value={"latest_sequence": 40}) as request:
            run._seed_sequence("http://127.0.0.1:8000", "x" * 48, outbox)
            request.assert_called_once_with("http://127.0.0.1:8000/api/v1/telemetry/sequence", "x" * 48)
        with patch.object(run, "_request_json") as request:
            run._seed_sequence("http://127.0.0.1:8000", "x" * 48, outbox)
            request.assert_not_called()

    def setUp(self):
        import tempfile
        self.temp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_request_attaches_device_key_header_and_posts_json(self):
        class Response:
            status = 202
            def __enter__(self): return self
            def __exit__(self, *_args): return None
            def read(self, _limit): return b'{"sequence":7}'

        class Opener:
            request = None
            timeout = None
            def open(self, request, timeout):
                self.request = request
                self.timeout = timeout
                return Response()

        opener = Opener()
        payload = {"sequence": 7, "observations": []}
        with patch.object(run, "build_opener", return_value=opener) as build:
            result = run._request_json("http://127.0.0.1:8000/api/v1/telemetry", "secret-key", payload=payload)
        self.assertEqual(result, {"sequence": 7})
        self.assertEqual(opener.request.get_header("X-device-key"), "secret-key")
        self.assertEqual(json.loads(opener.request.data), payload)
        self.assertEqual(opener.timeout, 5)
        build.assert_called_once_with(run.NoRedirect)


if __name__ == "__main__":
    unittest.main()
