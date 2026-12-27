from pathlib import Path
import os

# ASR mode: "asrcore" (default) delegates transcription to the local ASRCore
# service over /tmp/asr_core.sock; "cloud" calls the DashScope cloud ASR
# (qwen3-asr-flash) directly, so GPU-less machines need no local ASRCore.
# Requires DASHSCOPE_API_KEY in the environment when set to "cloud".
ASR_MODE = os.environ.get("VTT_ASR_MODE", "asrcore")

# Audio settings
SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_SIZE = 1024

# Socket IPC
SOCKET_PATH = '/tmp/voice_to_text.sock'

# Beep sounds (visual OSD notifications remain enabled independently)
PLAY_BEEPS = False
START_BEEP_FREQ = 784
FINISH_BEEP_FREQ = 523
START_BEEP_DURATION = 0.24
FINISH_BEEP_DURATION = 0.12

# Text insertion
XDOTOOL_TIMEOUT = 10
# Keystroke delay for the xdotool-type fallback path (used only when no
# clipboard tool is installed).  CJK input via xdotool remaps keycodes per
# character and races with the receiving app; a larger delay reduces
# dropped characters.  The primary clipboard path is unaffected.
XDOTOOL_TYPE_DELAY_MS = 30
# WM_CLASS values (lowercased) of terminal emulators where Ctrl+V is
# swallowed by the shell/readline (quoted-insert) and the emulator's paste
# shortcut is Ctrl+Shift+V instead.
TERMINAL_WM_CLASSES = {
    'gnome-terminal-server', 'gnome-terminal', 'org.gnome.terminal',
    'xterm', 'uxterm', 'kitty', 'alacritty', 'konsole', 'tilix',
    'terminator', 'wezterm', 'foot', 'st', 'urxvt', 'guake', 'tilda',
    'xfce4-terminal', 'lxterminal', 'mate-terminal', 'ptyxis', 'kgx',
}

# Wayland insertion via ydotool (kernel /dev/uinput; compositor-agnostic,
# reaches native Wayland and XWayland windows alike).  ydotool uploads one
# keymap covering the whole string before emitting events, so CJK input
# does not race the way xdotool's per-character remapping does.
YDOTOOL_TYPE_DELAY_MS = 25
YDOTOOL_TIMEOUT = 10  # base seconds; scaled up for long texts

# Paste shortcut sent via ydotool on Wayland, as raw keycodes (ydotool 1.0.x
# `key` accepts "<evdev-code>:<pressed>" events only).
# Ctrl+Shift+V (29=LEFTCTRL, 42=LEFTSHIFT, 47=V) instead of Shift+Insert:
# GNOME Terminal 3.52 / VTE 0.76 (e.g. on a remote X11 desktop reached via
# Remmina/RDP) does NOT paste on Shift+Insert, while Ctrl+Shift+V is the
# standard terminal paste shortcut and also acts as paste-plain-text in
# browsers/Electron.  Shift+Insert is silently ignored there, so the
# previously chosen shortcut made voice insertion a no-op in remote tunnels.
# Override with e.g. VTT_WAYLAND_PASTE=shift-insert if a Wayland app needs it.
_WAYLAND_PASTE_KEYS = {
    'ctrl-shift-v': ['29:1', '42:1', '47:1', '47:0', '42:0', '29:0'],
    'shift-insert': ['42:1', '110:1', '110:0', '42:0'],
}
WAYLAND_PASTE_KEYS = _WAYLAND_PASTE_KEYS[
    os.environ.get('VTT_WAYLAND_PASTE', 'ctrl-shift-v')]

# Model
MODEL_SIZE_DEFAULT = 'Qwen3-ASR-1.7B'
MODEL_CHOICES = ['qwen3-asr-0.6b', 'Qwen3-ASR-1.7B']

# Audio output control
MUTE_SPEAKERS_DURING_RECORDING = True

# Recording archive
SAVE_RECORDINGS = True  # Set False to disable archiving to ~/voice_recordings/

# Toggle
SOCKET_FILE = Path(SOCKET_PATH)
STOP_TIMEOUT = 30.0
STARTUP_TIMEOUT = 5.0

# Persistent daemon
IDLE_TIMEOUT_SECONDS = 1800
IDLE_CHECK_INTERVAL = 60
MIN_TRANSITION_INTERVAL = 0.2
SHUTDOWN_TRANSCRIBE_GRACE = 15.0
MIN_RECORDING_DURATION = 0.5
