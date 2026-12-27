import os
import shutil
import subprocess
import time

from .config import (
    XDOTOOL_TIMEOUT,
    XDOTOOL_TYPE_DELAY_MS,
    YDOTOOL_TIMEOUT,
    YDOTOOL_TYPE_DELAY_MS,
    TERMINAL_WM_CLASSES,
    WAYLAND_PASTE_KEYS,
)
from .x11_env import get_x11_env


class TextInserter:
    """Insert text at the cursor.

    Wayland sessions: xclip/xsel write the XWayland clipboard (mutter
    bridges X11 selections to Wayland automatically, so native Wayland
    apps paste it), then ``ydotool key`` sends Ctrl+Shift+V.  This is
    the standard terminal paste shortcut (GNOME Terminal 3.52 / VTE
    0.76 does NOT honor Shift+Insert, which made insertion into a
    remote GNOME Terminal over Remmina/RDP a no-op) and also performs
    paste-plain-text in browsers/Electron.  Both CLIPBOARD and PRIMARY
    selections are written.  wl-clipboard is deliberately NOT used: it
    pops up a 1x1 focus-grabbing window per call (flickering NVIDIA
    eglstreams desktops) and hangs when that window is never focused.
    ydotool's own ``type`` is the fallback — upstream it is ASCII-only
    (issue #275), so CJK text needs the clipboard path.

    X11 sessions: X11 clipboard (xclip/xsel) + Ctrl+V.  Pasting is atomic,
    so no characters are lost.  ``xdotool type`` is kept only as a fallback
    when no clipboard tool is installed — it is known to drop CJK
    characters because it synthesises them by remapping spare keycodes and
    reusing them for subsequent characters, racing with the receiving
    application.
    """

    @staticmethod
    def _is_wayland():
        return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"

    @staticmethod
    def check_xdotool():
        try:
            result = subprocess.run(
                ['xdotool', 'version'],
                capture_output=True, timeout=2,
                env=get_x11_env()
            )
            return result.returncode == 0
        except Exception:
            return False

    @staticmethod
    def insert(text):
        if not text or not text.strip():
            print("  (No text to insert)")
            return False

        if TextInserter._is_wayland():
            clip_tool = shutil.which("xclip") or shutil.which("xsel")
            if clip_tool and shutil.which("ydotool"):
                return TextInserter._insert_via_wayland_bridge(text, clip_tool)
            if shutil.which("ydotool"):
                print("  ⚠ No clipboard tool (xclip/xsel); using ydotool "
                      "type (ASCII-only, upstream issue #275)")
                return TextInserter._insert_via_ydotool(text)
            print("  ⚠ Wayland session but neither xclip/xsel nor ydotool "
                  "installed; falling back to X11 path "
                  "(only reaches XWayland windows)")

        env = get_x11_env()

        clip_tool = shutil.which("xclip") or shutil.which("xsel")
        if clip_tool:
            return TextInserter._insert_via_clipboard(text, env, clip_tool)

        print("  ⚠ No clipboard tool (xclip/xsel), falling back to xdotool type")
        return TextInserter._insert_via_xdotool(text, env)

    # Raw "<evdev-code>:<pressed>" events for ydotool 1.0.x `key`.
    # Symbolic names are silently ignored, while Ubuntu's older 0.1.8
    # client does the opposite and mangles raw codes into digit
    # keypresses.  The installed 1.0.4 in /usr/local/bin takes raw.
    _PASTE_KEYS = WAYLAND_PASTE_KEYS

    @staticmethod
    def _insert_via_wayland_bridge(text, clip_tool):
        """Paste text via the XWayland clipboard bridge + Ctrl+Shift+V,
        preserving the previous selection contents.

        Both CLIPBOARD and PRIMARY are written: VTE terminals paste
        CLIPBOARD on Ctrl+Shift+V, and middle-click / Shift+Insert paths
        in xterm-style emulators read PRIMARY; writing only CLIPBOARD
        would leave stale PRIMARY text there.
        """
        env = get_x11_env()
        previous = TextInserter._clipboard_read(clip_tool, env)
        previous_primary = TextInserter._clipboard_read(
            clip_tool, env, selection="primary")
        try:
            TextInserter._clipboard_write(clip_tool, text.encode("utf-8"), env)
            TextInserter._clipboard_write(clip_tool, text.encode("utf-8"),
                                          env, selection="primary")
            subprocess.run(
                ["ydotool", "key"] + TextInserter._PASTE_KEYS,
                check=True, timeout=YDOTOOL_TIMEOUT,
            )
            # Give the target application a moment to read the selection
            # from the clipboard owner before restoring it.
            time.sleep(0.5)
            return True
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            # Xwayland runs on-demand and respawns with a fresh auth cookie;
            # the env captured above may already be stale. Re-resolve and
            # retry once before falling back to the ASCII-only ydotool path
            # (which drops CJK text).
            env = get_x11_env()
            try:
                TextInserter._clipboard_write(clip_tool, text.encode("utf-8"), env)
                TextInserter._clipboard_write(clip_tool, text.encode("utf-8"),
                                              env, selection="primary")
                subprocess.run(
                    ["ydotool", "key"] + TextInserter._PASTE_KEYS,
                    check=True, timeout=YDOTOOL_TIMEOUT,
                )
                time.sleep(0.5)
                print("  ✓ Clipboard paste succeeded on retry (fresh XAUTHORITY)")
                return True
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                print(f"  ✗ Wayland clipboard insertion failed: {e}, "
                      "falling back to ydotool type")
                return TextInserter._insert_via_ydotool(text)
        finally:
            for data, selection in ((previous, "clipboard"),
                                    (previous_primary, "primary")):
                if data is not None:
                    try:
                        TextInserter._clipboard_write(
                            clip_tool, data, env, selection=selection)
                    except Exception:
                        pass

    @staticmethod
    def _insert_via_ydotool(text):
        """Type text via /dev/uinput (ydotoold must be running)."""
        # Scale the timeout with text length so long dictations are not
        # cut off: worst case is delay per char plus daemon overhead.
        timeout = max(YDOTOOL_TIMEOUT,
                      len(text) * YDOTOOL_TYPE_DELAY_MS / 1000 * 3 + 5)
        try:
            subprocess.run(
                ['ydotool', 'type', '--key-delay', str(YDOTOOL_TYPE_DELAY_MS),
                 '--', text],
                check=True, timeout=timeout,
            )
            return True
        except subprocess.CalledProcessError as e:
            print(f"  ✗ Error inserting text via ydotool: {e}")
            return False
        except subprocess.TimeoutExpired:
            print("  ✗ Error: ydotool timed out")
            return False

    @staticmethod
    def _insert_via_xdotool(text, env):
        """Type text keystroke-by-keystroke (fallback; may drop CJK chars)."""
        try:
            subprocess.run(
                ['xdotool', 'type', '--clearmodifiers',
                 '--delay', str(XDOTOOL_TYPE_DELAY_MS), '--', text],
                check=True,
                timeout=XDOTOOL_TIMEOUT,
                env=env
            )
            return True
        except subprocess.CalledProcessError as e:
            print(f"  ✗ Error inserting text: {e}")
            return False
        except subprocess.TimeoutExpired:
            print("  ✗ Error: xdotool timed out")
            return False

    @staticmethod
    def _paste_shortcut(env):
        """Return the paste shortcut appropriate for the focused window.

        Terminal emulators intercept Ctrl+Shift+V as paste; Ctrl+V there is
        passed to the shell/readline as quoted-insert and pastes nothing.
        GUI applications (and terminal apps that handle Ctrl+V themselves,
        like VS Code or Claude Code) use Ctrl+V.
        """
        try:
            wid = subprocess.run(
                ['xdotool', 'getactivewindow'],
                capture_output=True, text=True, timeout=2, env=env,
            ).stdout.strip()
            if wid:
                out = subprocess.run(
                    ['xprop', '-id', wid, 'WM_CLASS'],
                    capture_output=True, text=True, timeout=2, env=env,
                ).stdout
                classes = {c.strip().strip('"').lower() for c in
                           out.split('=', 1)[1].split(',')} if '=' in out else set()
                if classes & TERMINAL_WM_CLASSES:
                    return 'ctrl+shift+v'
        except Exception:
            pass
        return 'ctrl+v'

    @staticmethod
    def _clipboard_read(clip_tool, env, selection="clipboard"):
        """Best-effort read of the current selection contents."""
        try:
            if "xclip" in clip_tool:
                cmd = [clip_tool, "-selection", selection, "-out"]
            else:
                if selection == "primary":
                    cmd = [clip_tool, "--primary", "--output"]
                else:
                    cmd = [clip_tool, "--clipboard", "--output"]
            result = subprocess.run(
                cmd, capture_output=True, timeout=2, env=env
            )
            return result.stdout if result.returncode == 0 else None
        except Exception:
            return None

    @staticmethod
    def _clipboard_write(clip_tool, data, env, selection="clipboard"):
        if "xclip" in clip_tool:
            cmd = [clip_tool, "-selection", selection, "-in"]
        else:
            if selection == "primary":
                cmd = [clip_tool, "--primary", "--input"]
            else:
                cmd = [clip_tool, "--clipboard", "--input"]
        subprocess.run(cmd, input=data, check=True, timeout=5, env=env)

    @staticmethod
    def _insert_via_clipboard(text, env, clip_tool):
        """Paste text via the X11 clipboard, preserving its previous contents."""
        previous = TextInserter._clipboard_read(clip_tool, env)
        try:
            TextInserter._clipboard_write(clip_tool, text.encode("utf-8"), env)
            paste_key = TextInserter._paste_shortcut(env)
            subprocess.run(
                ["xdotool", "key", "--clearmodifiers", paste_key],
                check=True, timeout=XDOTOOL_TIMEOUT, env=env,
            )
            # Give the target application a moment to finish reading the
            # selection from the clipboard owner before restoring it.
            time.sleep(0.5)
            return True
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            print(f"  ✗ Clipboard insertion failed: {e}, falling back to xdotool type")
            return TextInserter._insert_via_xdotool(text, env)
        finally:
            if previous is not None:
                try:
                    TextInserter._clipboard_write(clip_tool, previous, env)
                except Exception:
                    pass
