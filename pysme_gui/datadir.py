"""Where PySME keeps model atmospheres and NLTE grids.

PySME reads the places from ``~/.sme/config.json``, a file the interface shares
with the user's own scripts. Only the entries below are changed here; no data is
moved.

The hydrogen line profiles (``data.hlineprof``) stay where they are: PySME
unpacks them when it is imported, so on a disk that is not connected it could not
be imported at all, and the interface would not start.
"""

import json
import os
import shutil
import tempfile

from .session import UserError

CONFIG = "~/.sme/config.json"
DEFAULT = "~/.sme"
# What PySME uses, and where each lies in the chosen folder.
PLACES = {
    "data.atmospheres": "atmospheres",
    "data.nlte_grids": "nlte_grids",
    "data.cache.atmospheres": "atmospheres/cache",
    "data.cache.nlte_grids": "nlte_grids/cache",
}
SHOWN = ("data.atmospheres", "data.nlte_grids")


def config_path():
    return os.path.expanduser(CONFIG)


def _full(path):
    return os.path.normcase(os.path.abspath(os.path.expanduser(path)))


def _read():
    """The configuration as it stands; {} where there is no file yet."""
    try:
        with open(config_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("it does not hold a list of settings")
    return data


def _common_folder(paths):
    """The folder holding both under their usual names, or None."""
    parents = []
    for key, path in paths.items():
        parent, name = os.path.split(os.path.normpath(os.path.expanduser(path)))
        if os.path.normcase(name) != os.path.normcase(PLACES[key]):
            return None
        parents.append(parent)
    return parents[0] if len({_full(p) for p in parents}) == 1 else None


def describe():
    """What the settings page shows."""
    error = None
    try:
        data = _read()
    except (OSError, ValueError) as exc:
        data, error = {}, f"{config_path()} cannot be read: {exc}"
    paths = {key: str(data.get(key) or f"{DEFAULT}/{PLACES[key]}") for key in SHOWN}
    folder = _common_folder(paths)
    default = folder is not None and _full(folder) == _full(DEFAULT)
    # The default folders need no word when absent: PySME makes them itself.
    missing = [] if default else [path for path in paths.values()
                                  if not os.path.isdir(os.path.expanduser(path))]
    problem = error
    if missing:
        problem = (f"Model data folder not found: {', '.join(missing)}. Connect the "
                   "disk, or choose another folder under Updates & settings → Advanced.")
    return {
        "config": os.path.normpath(config_path()),     # in full: not all know "~"
        "folder": DEFAULT if default else folder,        # None: set one by one
        "default": default,
        "atmospheres": paths["data.atmospheres"],
        "nlte_grids": paths["data.nlte_grids"],
        "problem": problem,
    }


def _prepare(folder):
    """Make the two folders in ``folder`` and see that they can be written."""
    parent = os.path.dirname(folder)
    if not os.path.isdir(folder) and not os.path.isdir(parent):
        raise UserError(f"There is no folder {parent}.")
    try:
        for key in SHOWN:
            place = os.path.join(folder, PLACES[key])
            os.makedirs(place, exist_ok=True)
            with tempfile.TemporaryFile(dir=place):
                pass
    except OSError as exc:
        raise UserError(f"Model data cannot be kept in {folder}: {exc.strerror or exc}")


def choose(folder):
    """Keep model data in ``folder`` from now on; None or "" for the default."""
    try:
        data = _read()
    except (OSError, ValueError) as exc:
        # Writing would lose whatever else the user put there.
        raise UserError(f"{config_path()} cannot be read, so it was left alone: {exc}")
    if folder:
        folder = os.path.expanduser(str(folder).strip())
        if not os.path.isabs(folder):
            raise UserError("Give the full path of a folder.")
        folder = os.path.normpath(folder)
        name = os.path.basename(folder)
        if os.path.normcase(name) in (os.path.normcase(PLACES[key]) for key in SHOWN):
            raise UserError(f"Choose the folder above “{name}”: PySME keeps “atmospheres” "
                            "and “nlte_grids” inside the folder chosen.")
        if _full(folder) == _full(DEFAULT):
            folder = None
    if folder:
        _prepare(folder)
        values = {key: os.path.join(folder, *place.split("/")) for key, place in PLACES.items()}
    else:
        values = {key: f"{DEFAULT}/{place}" for key, place in PLACES.items()}

    # PySME makes this file when it is imported; a link to it stays a link.
    target = os.path.realpath(config_path())
    os.makedirs(os.path.dirname(target), exist_ok=True)
    existed = os.path.exists(target)
    if existed:
        shutil.copy2(target, target + ".bak")
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(target), prefix="config.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(dict(data, **values), stream, indent=4)
        if existed:
            shutil.copymode(target, temp)
        else:
            os.chmod(temp, 0o644)
        os.replace(temp, target)
    except BaseException:
        if os.path.exists(temp):
            os.remove(temp)
        raise
