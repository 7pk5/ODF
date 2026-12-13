"""
GNOME global shortcut for ODF (Linux).

On Wayland an app cannot grab a global hotkey, so the desktop owns it: a GNOME
custom keyboard shortcut runs `main.py --toggle`, which tells the running ODF
to show or hide (see utils/single_instance.py).

    python main.py --install-shortcut              # Super+K (default)
    python main.py --install-shortcut "<Ctrl><Alt>k"
    python main.py --remove-shortcut
"""

import ast
import os
import shlex
import shutil
import subprocess
import sys

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KEY_SCHEMA = SCHEMA + ".custom-keybinding"
PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/odf/"
DEFAULT_BINDING = "<Super>k"


def available() -> bool:
    return sys.platform.startswith("linux") and shutil.which("gsettings") is not None


def _get(schema, key, path=None):
    target = f"{schema}:{path}" if path else schema
    out = subprocess.run(["gsettings", "get", target, key],
                         capture_output=True, text=True, timeout=5)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return out.stdout.strip()


def _set(schema, key, value, path=None):
    target = f"{schema}:{path}" if path else schema
    subprocess.run(["gsettings", "set", target, key, value],
                   check=True, capture_output=True, text=True, timeout=5)


def _paths():
    raw = _get(SCHEMA, "custom-keybindings")
    raw = raw.replace("@as ", "")
    return list(ast.literal_eval(raw))


def toggle_command() -> str:
    if getattr(sys, "frozen", False):
        return f"{shlex.quote(sys.executable)} --toggle"
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return f"{shlex.quote(sys.executable)} {shlex.quote(main)} --toggle"


def install(binding: str = DEFAULT_BINDING) -> str:
    paths = _paths()
    if PATH not in paths:
        _set(SCHEMA, "custom-keybindings", str(paths + [PATH]))
    _set(KEY_SCHEMA, "name", "'ODF search'", PATH)
    _set(KEY_SCHEMA, "command", repr(toggle_command()), PATH)
    _set(KEY_SCHEMA, "binding", repr(binding), PATH)
    return binding


def remove():
    paths = _paths()
    if PATH in paths:
        paths.remove(PATH)
        _set(SCHEMA, "custom-keybindings", str(paths))
    for key in ("name", "command", "binding"):
        subprocess.run(["gsettings", "reset", f"{KEY_SCHEMA}:{PATH}", key],
                       capture_output=True, timeout=5)


def current_binding():
    """The installed ODF binding (e.g. '<Super>k'), or None."""
    if not available():
        return None
    try:
        if PATH not in _paths():
            return None
        b = ast.literal_eval(_get(KEY_SCHEMA, "binding", PATH))
        return b or None
    except Exception:
        return None


def key_cap(binding: str) -> str:
    """'<Super>k' → 'Super K', '<Primary><Alt>k' → 'Ctrl Alt K'."""
    names = {"primary": "Ctrl", "control": "Ctrl", "ctrl": "Ctrl", "super": "Super",
             "alt": "Alt", "shift": "Shift"}
    parts, rest = [], binding
    while rest.startswith("<"):
        mod, rest = rest[1:].split(">", 1)
        parts.append(names.get(mod.lower(), mod))
    parts.append(rest.upper() if len(rest) == 1 else rest)
    return " ".join(parts)
