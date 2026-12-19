# CLAUDE.md

This file provides guidance to Claude Code when working in the `voice_to_text` repository.

## Project Overview

`voice_to_text` is a system-wide voice input tool for Linux. Press a shortcut (or the LP998 Bluetooth button), speak, press again, and transcribed text is inserted at the cursor — via `ydotool` (uinput, Wayland sessions) or `xdotool`/xclip (X11 sessions).

The daemon is intentionally lightweight: it records audio and delegates transcription to the shared **ASRCore** service (`/home/ccc/projects/asr_core`) over a Unix domain socket. There are no ML imports in this repository.

## Architecture

```
voice_to_text/
├── src/voice_to_text/
│   ├── cli.py              # CLI entry point
│   ├── service.py          # Persistent daemon: recording, IPC, ASR client
│   ├── cloud_asr.py        # CloudASRClient — direct DashScope mode (VTT_ASR_MODE=cloud)
│   ├── recorder.py         # pyaudio-based audio recorder (no ML imports)
│   ├── inserter.py         # Text insertion: ydotool (Wayland) / xclip+xdotool (X11)
│   ├── toggle.py           # Socket client; cold-starts the systemd service on demand
│   └── config.py           # Constants
├── scripts/
│   ├── voice-to-text-t     # Keyboard shortcut target
│   ├── lp998_listener.py   # UGREEN LP998 Bluetooth touch-ring listener
│   ├── beep_start.wav      # Start-recording beep
│   └── beep_finish.wav     # Stop-recording beep
├── services/               # systemd user units
├── doc/                    # Documentation
│   └── voice_to_text_spec.md
├── restart-services.sh     # Convenience wrapper around systemctl
├── pyproject.toml
└── README.md
```

## Environment

```bash
cd /home/ccc/projects/voice_to_text
uv sync
uv pip install -e .
```

`voice_to_text` depends on the local `asr-core` package:

```toml
asr-core @ file:///home/ccc/projects/asr_core
```

## Running

### systemd services (recommended)

```bash
systemctl --user enable --now asr-core
systemctl --user enable --now voice-to-text
systemctl --user enable --now lp998-listener
```

Or use the convenience script:

```bash
./restart-services.sh
```

### Manual

```bash
# Terminal 1: start the voice-to-text daemon
.venv/bin/python3 -m voice_to_text

# Terminal 2: toggle recording
.venv/bin/python3 scripts/voice-to-text-t
```

The daemon auto-starts ASRCore via `ASRCoreClient(auto_start=True)` if `/tmp/asr_core.sock` is missing.
All toggle entry points cold-start `voice-to-text.service` through systemd and then send `TOGGLE`;
they must not spawn Python directly, which would bypass service environment overrides such as cloud ASR mode.

## Web dashboard

The dashboard was moved into ASRCore. Open http://localhost:8125 to:

- Monitor ASRCore model status
- Load/unload ASR models
- Start/stop/restart services
- View live logs from `journalctl`

## Key sockets

- `/tmp/asr_core.sock` — ASRCore HTTP-over-Unix-socket
- `/tmp/voice_to_text.sock` — voice-to-text daemon toggle command

## Important notes

- The daemon is lightweight; heavy model loading happens in ASRCore.
- Cloud mode: `VTT_ASR_MODE=cloud` + `DASHSCOPE_API_KEY` bypasses ASRCore entirely and
  calls DashScope qwen3-asr-flash directly (via asr_core.cloud_transcriber) — for
  GPU-less machines. Billed per token; audio leaves the machine.
- `voice-to-text` auto-starts ASRCore via `ASRCoreClient(auto_start=True)` if the socket is missing.
- Model files live in ASRCore, not in this repository. Do not store models here.
- The LP998 listener is the only hardware-specific component.
- Recordings are archived to `~/voice_recordings/` for future model training.
- Use `journalctl --user -fu voice-to-text -u asr-core` for live logs.
- Beeps are disabled by default (`PLAY_BEEPS = False` in `config.py`). When
  enabled, they use `aplay` → PipeWire default sink (failures are swallowed by
  design, so a misrouted default sink means silent beeps, not errors). Intended routing
  on this machine: output = GPU HDMI (BT auto-takes-over on connect), input =
  UGREEN dongle pinned to `input:analog-stereo` profile (its output is
  unusable and must stay hidden). See README "No beep sound".
