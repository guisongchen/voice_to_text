"""Tests for toggle process matching and daemon lifecycle."""
from unittest.mock import patch, MagicMock

from voice_to_text.toggle import find_processes, main, start_recording


class TestFindProcesses:
    def _mock_pgrep(self, output):
        """Return a mock subprocess.run result for pgrep."""
        result = MagicMock()
        result.returncode = 0
        result.stdout = output
        return result

    def test_matches_daemon_module(self):
        output = "12345 /home/ccc/projects/voice_to_text/.venv/bin/python3 -m voice_to_text --start-recording\n"
        with patch("voice_to_text.toggle.subprocess.run", return_value=self._mock_pgrep(output)):
            pids = find_processes()
        assert pids == ["12345"]

    def test_skips_toggle_script(self):
        output = (
            "12345 /home/ccc/.venv/bin/python3 -m voice_to_text\n"
            "12346 /home/ccc/.venv/bin/python3 scripts/voice-to-text-t\n"
        )
        with patch("voice_to_text.toggle.subprocess.run", return_value=self._mock_pgrep(output)):
            pids = find_processes()
        assert pids == ["12345"]

    def test_skips_listener(self):
        output = (
            "12345 /home/ccc/.venv/bin/python3 -m voice_to_text\n"
            "12346 /home/ccc/.venv/bin/python3 scripts/lp998_listener.py\n"
        )
        with patch("voice_to_text.toggle.subprocess.run", return_value=self._mock_pgrep(output)):
            pids = find_processes()
        assert pids == ["12345"]

    def test_skips_grep_and_bash(self):
        output = (
            "12345 grep voice.to.text\n"
            "12346 /bin/bash -c voice-to-text\n"
            "12347 bash scripts/voice-to-text-t\n"
        )
        with patch("voice_to_text.toggle.subprocess.run", return_value=self._mock_pgrep(output)):
            pids = find_processes()
        assert pids == []

    def test_skips_non_daemon_matches(self):
        """Editors and log viewers that mention voice_to_text should not match."""
        output = (
            "12345 code /home/ccc/projects/voice_to_text/service.py\n"
            "12346 tail -f /tmp/voice_to_text.log\n"
        )
        with patch("voice_to_text.toggle.subprocess.run", return_value=self._mock_pgrep(output)):
            pids = find_processes()
        assert pids == []

    def test_empty_output(self):
        with patch("voice_to_text.toggle.subprocess.run", return_value=self._mock_pgrep("")):
            pids = find_processes()
        assert pids == []

    def test_pgrep_not_found(self):
        with patch("voice_to_text.toggle.subprocess.run", side_effect=FileNotFoundError):
            pids = find_processes()
        assert pids == []


class TestSystemdColdStart:
    def test_starts_service_then_toggles(self, tmp_path):
        socket_path = tmp_path / "voice_to_text.sock"
        result = MagicMock(returncode=0, stdout="", stderr="")

        def start_service(*args, **kwargs):
            # The real daemon creates its socket after systemctl starts it.
            socket_path.touch()
            return result

        with (
            patch("voice_to_text.toggle.STARTING_MARKER", tmp_path / "starting"),
            patch("voice_to_text.toggle.SOCKET_FILE", socket_path),
            patch("voice_to_text.toggle.cleanup_stale"),
            patch("voice_to_text.toggle.subprocess.run", side_effect=start_service) as run,
            patch("voice_to_text.toggle.send_toggle", return_value="STARTED") as send,
        ):
            assert start_recording() is True

        run.assert_called_once_with(
            ["systemctl", "--user", "start", "voice-to-text.service"],
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        send.assert_called_once_with()

    def test_service_start_failure_does_not_fall_back_to_popen(self, tmp_path):
        result = MagicMock(returncode=1, stdout="", stderr="start failed")
        with (
            patch("voice_to_text.toggle.STARTING_MARKER", tmp_path / "starting"),
            patch("voice_to_text.toggle.SOCKET_FILE", tmp_path / "socket"),
            patch("voice_to_text.toggle.cleanup_stale"),
            patch("voice_to_text.toggle.subprocess.run", return_value=result),
            patch("voice_to_text.toggle.subprocess.Popen") as popen,
            patch("voice_to_text.toggle.send_toggle") as send,
        ):
            assert start_recording() is False

        popen.assert_not_called()
        send.assert_not_called()

    def test_warm_daemon_does_not_start_service(self):
        with (
            patch("voice_to_text.toggle.find_processes", return_value=["12345"]),
            patch("voice_to_text.toggle.send_toggle", return_value="STARTED"),
            patch("voice_to_text.toggle.start_recording") as cold_start,
        ):
            assert main() == 0

        cold_start.assert_not_called()
