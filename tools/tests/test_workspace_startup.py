import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_integrated_workspace import check_services, occupied_ports


class WorkspaceStartupTests(unittest.TestCase):
    def test_detects_occupied_frontend_port(self):
        with patch("run_integrated_workspace.socket.socket") as factory:
            probe = factory.return_value.__enter__.return_value
            probe.connect_ex.side_effect = [10061, 0]
            self.assertEqual(occupied_ports(), [4174])

    def test_reports_failed_service(self):
        process = MagicMock()
        process.poll.return_value = 1
        process.returncode = 1
        with self.assertRaisesRegex(RuntimeError, "Frontend exited with code 1"):
            check_services([("Frontend", process)])

    def test_running_service_is_healthy_for_process_check(self):
        process = MagicMock()
        process.poll.return_value = None
        check_services([("API", process)])
