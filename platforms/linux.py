"""
Everything ODF does differently on LINUX.

Imported automatically by platforms/__init__.py when ODF runs on Linux.
platforms/windows.py offers the same function names for Windows.

The big difference is the global hotkey. On Wayland (the modern Linux display
system) an app is NOT allowed to listen to keys typed into other apps. So the
desktop owns the shortcut: a GNOME custom shortcut (Super+K) runs

    python main.py --toggle

and that short-lived copy tells the already-running ODF to show or hide
(see ui/single_instance.py). Set it up once with:

    python main.py --install-shortcut              # Super+K (default)
    python main.py --install-shortcut "<Ctrl><Alt>k"
    python main.py --remove-shortcut
"""

import ast
import logging
import os
import shlex
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)


# ── Where ODF keeps its files (packaged app only) ────────────────────────────

def user_data_dir() -> str:
    """~/.local/share/ODF — the standard Linux place for app data
    (or $XDG_DATA_HOME/ODF if the user changed that setting)."""
    base = os.environ.get("XDG_DATA_HOME",
                          os.path.join(os.path.expanduser("~"), ".local", "share"))
    return os.path.join(base, "ODF")


# ── Opening files ────────────────────────────────────────────────────────────

def open_file(path: str) -> bool:
    """Open a document with its default app. xdg-open is Linux's standard
    "open this with whatever the user prefers" command."""
    if not os.path.exists(path):
        log.warning("Not found: %s", path)
        return False
    try:
        # Popen starts it and returns at once, so ODF's window doesn't freeze
        subprocess.Popen(["xdg-open", path])
        return True
    except OSError:
        log.exception("Could not open %s", path)
        return False


def open_folder(path: str) -> bool:
    """Open a folder in the file manager (xdg-open handles folders too)."""
    return open_file(path)


# ── Startup check ────────────────────────────────────────────────────────────

def check_system() -> None:
    """Nothing to check. Windows needs the VC++ runtime for the AI engine; on
    Linux its equivalent (libstdc++) is part of every system already."""


def show_startup_error(title: str, text: str) -> None:
    """Error before Qt has started. Linux has no built-in popup we can rely on,
    so print it to the terminal (the caller already wrote it to odf.log)."""
    log.error("%s: %s", title, text)
    print(f"{title}\n{text}", file=sys.stderr)


# ── Global hotkey: Super+K via a GNOME custom shortcut ───────────────────────
# GNOME stores custom shortcuts in its settings database. `gsettings` is the
# command-line tool to read and write it. ODF's shortcut lives under its own
# path (".../custom-keybindings/odf/") with three values: name, command, binding.

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KEY_SCHEMA = SCHEMA + ".custom-keybinding"
PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/odf/"
DEFAULT_BINDING = "<Super>k"     # GNOME's spelling of Super+K


def gnome_available() -> bool:
    """True if the gsettings tool exists (i.e. a GNOME-style desktop)."""
    return shutil.which("gsettings") is not None


def _get(schema, key, path=None):
    """Read one GNOME setting, e.g. the list of custom shortcuts."""
    target = f"{schema}:{path}" if path else schema
    out = subprocess.run(["gsettings", "get", target, key],
                         capture_output=True, text=True, timeout=5)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return out.stdout.strip()


def _set(schema, key, value, path=None):
    """Write one GNOME setting."""
    target = f"{schema}:{path}" if path else schema
    subprocess.run(["gsettings", "set", target, key, value],
                   check=True, capture_output=True, text=True, timeout=5)


def _shortcut_paths():
    """All custom shortcuts the user has, as a Python list.
    gsettings prints them like "['/org/.../odf/']" (or "@as []" when empty)."""
    raw = _get(SCHEMA, "custom-keybindings").replace("@as ", "")
    return list(ast.literal_eval(raw))


def toggle_command() -> str:
    """The exact command GNOME runs on Super+K. Full paths, because GNOME starts
    it from the home folder, not from inside ODF/."""
    if getattr(sys, "frozen", False):
        return f"{shlex.quote(sys.executable)} --toggle"
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return f"{shlex.quote(sys.executable)} {shlex.quote(main)} --toggle"


def install_shortcut(binding: str = DEFAULT_BINDING) -> str:
    """Create (or update) ODF's GNOME shortcut."""
    paths = _shortcut_paths()
    if PATH not in paths:                       # add ODF to the user's list once
        _set(SCHEMA, "custom-keybindings", str(paths + [PATH]))
    _set(KEY_SCHEMA, "name", "'ODF search'", PATH)
    _set(KEY_SCHEMA, "command", repr(toggle_command()), PATH)
    _set(KEY_SCHEMA, "binding", repr(binding), PATH)
    return binding


def remove_shortcut() -> None:
    """Delete ODF's GNOME shortcut; the user's other shortcuts are untouched."""
    paths = _shortcut_paths()
    if PATH in paths:
        paths.remove(PATH)
        _set(SCHEMA, "custom-keybindings", str(paths))
    for key in ("name", "command", "binding"):
        subprocess.run(["gsettings", "reset", f"{KEY_SCHEMA}:{PATH}", key],
                       capture_output=True, timeout=5)


def current_binding():
    """The installed ODF binding (e.g. '<Super>k'), or None if not set up."""
    if not gnome_available():
        return None
    try:
        if PATH not in _shortcut_paths():
            return None
        return ast.literal_eval(_get(KEY_SCHEMA, "binding", PATH)) or None
    except Exception:
        return None


def key_cap(binding: str) -> str:
    """Turn GNOME's spelling into the search bar's key cap text:
    '<Super>k' → 'Super K', '<Primary><Alt>k' → 'Ctrl Alt K'."""
    names = {"primary": "Ctrl", "control": "Ctrl", "ctrl": "Ctrl", "super": "Super",
             "alt": "Alt", "shift": "Shift"}
    parts, rest = [], binding
    while rest.startswith("<"):                 # peel off each <Modifier>
        mod, rest = rest[1:].split(">", 1)
        parts.append(names.get(mod.lower(), mod))
    parts.append(rest.upper() if len(rest) == 1 else rest)
    return " ".join(parts)


# ── The shared hotkey interface (same names as windows.py) ───────────────────

def register_hotkey(on_toggle) -> str:
    """On Linux ODF does NOT listen for keys itself (Wayland forbids it), so
    on_toggle is unused: GNOME runs `main.py --toggle` instead. We only read
    which keys the shortcut uses, to show them in the search bar.
    Returns e.g. "Super K", or "" if no shortcut is installed."""
    binding = current_binding()
    if binding:
        log.info("GNOME shortcut %s runs ODF --toggle", binding)
        return key_cap(binding)
    log.info("No global shortcut; run `main.py --install-shortcut` to add one")
    return ""


def unregister_hotkey() -> None:
    """Nothing to release: the shortcut belongs to GNOME and should stay."""


def shortcut_cli(argv) -> int:
    """Handle `main.py --install-shortcut [binding]` and `--remove-shortcut`."""
    if not gnome_available():
        print("Couldn't find GNOME's gsettings tool. Bind any key to this command "
              f"in your desktop's keyboard settings instead:\n  {toggle_command()}")
        return 1
    if "--remove-shortcut" in argv:
        remove_shortcut()
        print("Removed the ODF shortcut.")
        return 0
    i = argv.index("--install-shortcut")
    binding = argv[i + 1] if len(argv) > i + 1 else DEFAULT_BINDING
    install_shortcut(binding)
    print(f"{key_cap(binding)} now shows and hides ODF.\nIt runs: {toggle_command()}")
    return 0
