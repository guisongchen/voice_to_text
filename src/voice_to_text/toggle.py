import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from .config import SOCKET_FILE, STARTUP_TIMEOUT


SERVICE_NAME = "voice-to-text.service"
STARTING_MARKER = Path("/tmp/voice_to_text.starting")


def find_processes():
    """Find voice-to-text daemon PIDs.

    Matches only processes running the voice_to_text module (python -m
    voice_to_text or the installed voice-to-text entry point), skipping
    toggle scripts, editors, log viewers, and other incidental matches.
    """
    pids = []
    try:
        result = subprocess.run(
            ["pgrep", "-a", "-f", "voice.to.text"],
            capture_output=True, text=True, timeout=3
        )
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n"):
                line = line.strip()
                if not line:
                    continue
                parts = line.split(None, 1)
                if len(parts) < 2:
                    continue
                pid, cmdline = parts
                # Positive match: must look like the daemon process.
                is_daemon = (
                    "-m voice_to_text" in cmdline
                    or "voice_to_text.cli" in cmdline
                    or cmdline.rstrip().endswith("/voice-to-text")
                )
                # Negative match: skip known non-daemon processes.
                skip = (
                    "voice-to-text-t" in cmdline
                    or "toggle" in cmdline
                    or "listener" in cmdline
                    or "grep" in cmdline
                    or "pgrep" in cmdline
                    or cmdline.startswith("/bin/bash")
                    or cmdline.startswith("bash ")
                )
                if is_daemon and not skip:
                    pids.append(pid)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return pids


def kill_processes():
    """Gracefully stop daemon processes: SIGTERM first, then SIGKILL after 3s."""
    pids = find_processes()
    if not pids:
        return

    # Phase 1: SIGTERM — allows graceful shutdown (speaker restore, socket cleanup).
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, ValueError):
            pass

    # Wait up to 3 seconds for processes to exit.
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        alive = []
        for pid in pids:
            try:
                os.kill(int(pid), 0)  # signal 0 = existence check
                alive.append(pid)
            except (ProcessLookupError, PermissionError, ValueError):
                pass
        if not alive:
            return
        time.sleep(0.1)

    # Phase 2: SIGKILL any survivors.
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, ValueError):
            pass


def send_toggle():
    """Send TOGGLE to the running daemon. Returns response string or None on connection failure."""
    if not SOCKET_FILE.exists():
        return None

    try:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(2.0)
        client.connect(str(SOCKET_FILE))
        client.sendall(b'TOGGLE\n')
        response = client.recv(1024).decode('utf-8').strip()
        client.close()
        return response
    except (socket.timeout, ConnectionRefusedError, FileNotFoundError):
        pass
    except Exception as e:
        print(f"  Warning: send_toggle error: {e}", file=sys.stderr)
    return None


def cleanup_stale():
    had_work = SOCKET_FILE.exists() or find_processes()
    if SOCKET_FILE.exists():
        SOCKET_FILE.unlink(missing_ok=True)
    kill_processes()
    if had_work:
        time.sleep(0.2)


def start_recording():
    """Start the systemd-managed daemon, then toggle it into recording.

    Starting Python directly here would bypass the service's Environment
    overrides (notably VTT_ASR_MODE=cloud) and silently select local ASR.
    """
    print("Starting recording...")

    # Sentinel to prevent double-spawn on rapid double-press
    starting_marker = STARTING_MARKER
    if starting_marker.exists():
        if time.time() - starting_marker.stat().st_mtime < 3.0:
            print("  (already starting, skipping)")
            return True

    cleanup_stale()
    starting_marker.touch()

    try:
        result = subprocess.run(
            ["systemctl", "--user", "start", SERVICE_NAME],
            capture_output=True,
            text=True,
            timeout=STARTUP_TIMEOUT + 5,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        starting_marker.unlink(missing_ok=True)
        print(f"  ✗ Error starting {SERVICE_NAME}: {e}", file=sys.stderr)
        return False

    if result.returncode != 0:
        starting_marker.unlink(missing_ok=True)
        detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
        print(f"  ✗ Error starting {SERVICE_NAME}: {detail}", file=sys.stderr)
        return False

    # systemctl returns when the process is started, not when its socket is
    # ready.  The service starts idle, so an explicit toggle is required.
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        response = send_toggle()
        if response == 'STARTED':
            print("✓ Recording started")
            return True
        if response is not None:
            starting_marker.unlink(missing_ok=True)
            print(f"  ✗ Daemon error: {response}", file=sys.stderr)
            return False
        time.sleep(0.05)

    starting_marker.unlink(missing_ok=True)
    print(
        f"  ✗ Timed out waiting for {SERVICE_NAME} socket after {STARTUP_TIMEOUT:.0f}s",
        file=sys.stderr,
    )
    return False


def main():
    daemon_running = SOCKET_FILE.exists() or find_processes()

    if daemon_running:
        result = send_toggle()
        if result is None:
            print("  ⚠ Daemon unresponsive, cleaning up and cold-starting...", file=sys.stderr)
            cleanup_stale()
            return 0 if start_recording() else 1
        if result == 'STARTED':
            print("✓ Recording started")
            return 0
        if result == 'STOPPED':
            print("✓ Stopping (transcribing)")
            return 0
        if result == 'BUSY':
            print("⚠ Daemon busy (transcribing), ignoring press")
            return 0
        print(f"✗ Daemon error: {result}", file=sys.stderr)
        return 1

    return 0 if start_recording() else 1


if __name__ == "__main__":
    sys.exit(main())
