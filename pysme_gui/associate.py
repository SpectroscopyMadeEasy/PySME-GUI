"""Let a double click on an .sme file open it in PySME-GUI (Windows and Linux).

The Mac app says so in its Info.plist. Elsewhere the installed interface does it
when it starts, so that installations made earlier get it with an interface
update, which does not run the installer again. The uninstallers take it away.

Only .sme, only for this user and only for the installation that runs. What the
user, or for everyone the computer, already opens .sme files with stays.

Only the standard library is used.
"""

import os
import shutil
import subprocess
import sys

from . import envmanager

# The uninstallers name these too: windows/install.ps1 and linux/install.sh.
PROG_ID = "PySME-GUI.sme"
MIME_TYPE = "application/x-pysme-sme"
MIME_PACKAGE = "pysme-gui.xml"
MIME_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="{MIME_TYPE}">
    <comment>SME structure</comment>
    <glob pattern="*.sme"/>
  </mime-type>
</mime-info>
"""


def register():
    """Do what this system needs. True if something was changed."""
    if sys.platform == "win32":
        return _windows()
    if sys.platform.startswith("linux"):
        return _linux()
    return False


# ------------------------------------------------------------------- Windows


def _managed_pythonw(home):
    """The pythonw.exe, one of this app's own, that can run the launcher.

    It is the one the shortcuts use: the interpreter that the PySME environments
    are made from. An environment's own would go when the environment is removed.
    """
    own = os.path.join(home, "python")
    chosen = envmanager.selection()[1]
    others = [info["id"] for info in envmanager.installed_envs()]
    for env_id in [chosen, *others]:
        if not env_id:
            continue
        try:
            path = os.path.join(envmanager.env_dir(env_id), "venv", "pyvenv.cfg")
            with open(path, encoding="utf-8") as handle:
                pairs = [line.split("=", 1) for line in handle if "=" in line]
        except OSError:
            continue
        for key, value in pairs:
            candidate = os.path.join(value.strip(), "pythonw.exe")
            if (key.strip() == "home" and os.path.isfile(candidate)
                    and envmanager.is_within(candidate, own)):
                return candidate
    return None


def _value(winreg, root, key, name):
    try:
        with winreg.OpenKey(root, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def _set(winreg, key, name, value):
    """Write a value of this user's, unless it is there already."""
    if _value(winreg, winreg.HKEY_CURRENT_USER, key, name) == value:
        return False
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
        winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)
    return True


def _windows():
    import winreg

    home = envmanager.app_home()
    launcher = os.path.join(home, "launch.py")
    pythonw = _managed_pythonw(home)
    if not os.path.isfile(launcher) or not pythonw:
        return False
    extension = r"Software\Classes\.sme"
    # A program installed for everyone has .sme files: a setting of this user's
    # would take them from it.
    if _value(winreg, winreg.HKEY_LOCAL_MACHINE, extension, ""):
        return False

    ours = rf"Software\Classes\{PROG_ID}"
    changed = _set(winreg, ours, "", "SME structure")
    icon = os.path.join(home, "pysme.ico")
    if os.path.isfile(icon):
        changed |= _set(winreg, ours + r"\DefaultIcon", "", icon)
    command = f'"{pythonw}" "{launcher}" "%1"'
    changed |= _set(winreg, ours + r"\shell\open\command", "", command)
    # Listed under "Open with" in any case; the default only if there is none.
    changed |= _set(winreg, extension + r"\OpenWithProgids", PROG_ID, "")
    if not _value(winreg, winreg.HKEY_CURRENT_USER, extension, ""):
        changed |= _set(winreg, extension, "", PROG_ID)
    if changed:
        _tell_explorer()
    return changed


def _tell_explorer():
    """Have Explorer look again, so that icons and double clicks follow at once."""
    try:
        import ctypes

        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    except (AttributeError, OSError):
        pass


# --------------------------------------------------------------------- Linux


def _linux():
    home = envmanager.app_home()
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    entry = os.path.join(data, "applications", "pysme-gui.desktop")
    try:
        with open(entry, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return False
    # Only the menu entry of the installation that runs: another may have written it.
    icon = os.path.join(home, "icon.png")
    if not any(line.startswith("Icon=") and os.path.abspath(line[5:]) == icon for line in lines):
        return False

    changed = []
    package = os.path.join(data, "mime", "packages", MIME_PACKAGE)
    try:
        with open(package, encoding="utf-8") as handle:
            present = handle.read()
    except OSError:
        present = None
    if present != MIME_XML:
        envmanager._write_text(package, MIME_XML)
        changed.append(("update-mime-database", os.path.join(data, "mime")))
    wanted = f"MimeType={MIME_TYPE};"
    if wanted not in lines:
        lines = [line for line in lines if not line.startswith("MimeType=")] + [wanted]
        envmanager._write_text(entry, "\n".join(lines) + "\n")
        changed.append(("update-desktop-database", os.path.join(data, "applications")))

    for tool, folder in changed:
        if shutil.which(tool):
            subprocess.run([tool, folder], check=False, timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return bool(changed)
