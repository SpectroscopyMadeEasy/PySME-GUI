"""Opening a file by dropping it onto the window, and by double-clicking it.

The double-click settings of Linux are checked here in folders of their own, and
Windows' registry by a stand-in; the real effect is checked by CI on each system.
"""

import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

import pytest

from pysme_gui import associate, envmanager, server as server_module
from pysme_gui.session import EXAMPLE_LINELIST, EXAMPLE_SPECTRUM, Session

from test_server_and_env import request, server  # noqa: F401  (a fixture)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
run_for_real = subprocess.run      # a fixture below puts a stand-in in its place


# ------------------------------------------------------------------- dropping


def drop(base, token, name, data):
    query = urllib.parse.urlencode({"name": name})
    headers = {"Content-Type": "application/octet-stream"}
    if token:
        headers["X-PySME-Token"] = token
    req = urllib.request.Request(f"{base}/api/drop?{query}", data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


@pytest.fixture
def example_sme(tmp_path):
    session = Session()
    session.load_example()
    session.sme.teff = 5123
    return read(session.save(str(tmp_path / "original.sme")))


def test_a_dropped_sme_file_opens_and_asks_where_to_be_saved(server, example_sme, tmp_path):
    app, base = server
    status, state = drop(base, app.token, "练习 1.sme", example_sme)
    assert status == 200, state
    assert app.session.sme.teff == 5123 and len(app.session.sme.linelist) > 10
    assert state["path"] is None and state["dropped_name"] == "练习 1.sme"
    assert state["dirty"] is False
    assert app.session.notes == ["Opened 练习 1.sme."]

    # Saving goes where the user says, and from then on there.
    saved = str(tmp_path / "mine.sme")
    status, _ = request(base, "/api/save", token=app.token, body={"path": saved})
    assert status == 200 and app.session.path == saved
    assert b"pysme-gui-drop" not in read(saved)


def test_other_dropped_files_leave_no_trace_of_the_copy_they_were_read_from(server, tmp_path):
    app, base = server
    status, state = drop(base, app.token, "my lines.lin", read(EXAMPLE_LINELIST))
    assert status == 200, state
    assert state["linelist"]["file"] == "my lines.lin"
    status, state = drop(base, app.token, "star.txt", read(EXAMPLE_SPECTRUM))
    assert status == 200, state
    assert app.session.obs is not None and app.session.notes[0] == "Imported star.txt."
    # A spectrum is added to the setup, which keeps its line list.
    assert len(app.session.sme.linelist) > 10 and state["dropped_name"] is None

    saved = app.session.save(str(tmp_path / "work.sme"))
    assert b"pysme-gui-drop" not in read(saved)


def test_a_dropped_file_that_cannot_be_read_changes_nothing(server, example_sme):
    app, base = server
    assert drop(base, app.token, "good.sme", example_sme)[0] == 200
    for name in ("broken.sme", "broken.lin", "broken.txt", "program.npy", "no ending"):
        status, answer = drop(base, app.token, name, b"\x00not what it says")
        assert status != 200, name
        assert "pysme-gui-drop" not in answer["error"] and "dropped." not in answer["error"], answer
        assert app.session.sme.teff == 5123 and app.session.dropped_name == "good.sme", name


def test_the_name_of_a_dropped_file_is_only_a_name(server, example_sme):
    app, base = server
    status, state = drop(base, app.token, "..\\..\\somewhere/else.sme", example_sme)
    assert status == 200, state
    assert state["dropped_name"] == "else.sme"


def test_only_a_dropped_file_may_be_large_and_it_needs_the_token(server, monkeypatch):
    app, base = server
    monkeypatch.setattr(server_module, "MAX_BODY", 100)
    text = b"# wave flux\n" + b"".join(b"%.3f 1.0\n" % (6436 + i / 100) for i in range(100))
    assert drop(base, app.token, "long.txt", text)[0] == 200
    assert request(base, "/api/new", token=app.token, body={"x": "y" * 200})[0] == 413
    monkeypatch.setattr(server_module, "MAX_DROP", 100)
    assert drop(base, app.token, "long.txt", text)[0] == 413
    assert drop(base, None, "long.txt", b"1 2\n")[0] == 403


def test_the_page_keeps_the_browser_from_opening_a_dropped_file():
    """Both events have to be held back, or the page is replaced by the file."""
    # Read as text: a checkout on Windows ends its lines differently.
    with open(os.path.join(REPO, "pysme_gui", "static", "app.js"), encoding="utf-8") as handle:
        script = handle.read()
    wiring = script[script.index("function wireDrop()"):script.index("window.guiCommand")]
    assert wiring.count("event.preventDefault()") == 2
    assert 'addEventListener("dragover", over)' in wiring
    assert 'addEventListener("drop"' in wiring and "\n  wireDrop();\n" in script


# ------------------------------------------------- double click: Linux

ENTRY = """[Desktop Entry]
Type=Application
Name=PySME
Exec="/somewhere/bin/pysme-gui" --from-menu %f
Icon={icon}
Terminal=false
"""


@pytest.fixture
def linux(tmp_path, monkeypatch):
    home, data = tmp_path / "app", tmp_path / "data"
    (data / "applications").mkdir(parents=True)
    entry = data / "applications" / "pysme-gui.desktop"
    entry.write_text(ENTRY.format(icon=home / "icon.png"), encoding="utf-8")
    ran = []
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("PYSME_GUI_HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setattr(associate.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(associate.subprocess, "run", lambda command, **_: ran.append(command[0]))
    return entry, data, ran


def test_linux_adds_the_file_type_once(linux):
    entry, data, ran = linux
    assert associate.register() is True
    text = entry.read_text(encoding="utf-8")
    assert "MimeType=application/x-pysme-sme;\n" in text
    assert 'Exec="/somewhere/bin/pysme-gui" --from-menu %f\n' in text
    package = data / "mime" / "packages" / "pysme-gui.xml"
    assert '<glob pattern="*.sme"/>' in package.read_text(encoding="utf-8")
    assert ran == ["update-mime-database", "update-desktop-database"]

    del ran[:]
    assert associate.register() is False and ran == []
    assert entry.read_text(encoding="utf-8") == text


def test_linux_mends_the_menu_entry_an_installer_has_rewritten(linux):
    entry, _, ran = linux
    associate.register()
    first = entry.read_text(encoding="utf-8")
    entry.write_text(first.replace("MimeType=application/x-pysme-sme;\n", ""), encoding="utf-8")
    del ran[:]
    assert associate.register() is True
    assert entry.read_text(encoding="utf-8") == first and ran == ["update-desktop-database"]


def test_linux_leaves_the_menu_entry_of_another_installation_alone(linux, tmp_path):
    entry, data, ran = linux
    entry.write_text(ENTRY.format(icon=tmp_path / "other" / "icon.png"), encoding="utf-8")
    assert associate.register() is False
    assert "MimeType" not in entry.read_text(encoding="utf-8")
    assert not (data / "mime").exists() and ran == []


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script")
def test_the_linux_uninstaller_removes_the_file_type(linux, tmp_path):
    entry, data, _ = linux
    associate.register()
    env = dict(os.environ, HOME=str(tmp_path), XDG_DATA_HOME=str(data),
               PYSME_GUI_HOME=str(tmp_path / "app"), PYSME_GUI_BIN=str(tmp_path / "bin"))
    done = run_for_real(["sh", os.path.join(REPO, "linux", "install.sh"), "--uninstall"],
                          env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert not entry.exists() and not (data / "mime" / "packages" / "pysme-gui.xml").exists()


# ----------------------------------------------- double click: Windows

EXTENSION = r"Software\Classes\.sme"
COMMAND = r"Software\Classes\PySME-GUI.sme\shell\open\command"


class Registry:
    """As much of ``winreg`` as is used."""

    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "user", "machine"
    KEY_SET_VALUE, REG_SZ = 2, 1

    class Key:
        def __init__(self, where):
            self.where = where

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def __init__(self):
        self.keys = {}

    def OpenKey(self, root, key):
        if (root, key) not in self.keys:
            raise FileNotFoundError(key)
        return self.Key((root, key))

    def CreateKeyEx(self, root, key, reserved, access):
        self.keys.setdefault((root, key), {})
        return self.Key((root, key))

    def QueryValueEx(self, handle, name):
        if name not in self.keys[handle.where]:
            raise FileNotFoundError(name)
        return self.keys[handle.where][name], self.REG_SZ

    def SetValueEx(self, handle, name, reserved, kind, value):
        self.keys[handle.where][name] = value

    def value(self, key, name="", root="user"):
        return self.keys.get((root, key), {}).get(name)


@pytest.fixture
def windows(tmp_path, monkeypatch):
    home = tmp_path / "用户 张" / "PySME-GUI"
    base = home / "python" / "cpython-3.12"
    venv = home / "envs" / "one" / "venv"
    base.mkdir(parents=True)
    venv.mkdir(parents=True)
    (base / "pythonw.exe").write_bytes(b"")
    (venv / "pyvenv.cfg").write_text(f"home = {base}\nuv = 0.13.10\n", encoding="utf-8")
    (home / "launch.py").write_text("", encoding="utf-8")
    registry = Registry()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setenv("PYSME_GUI_HOME", str(home))
    monkeypatch.setattr(envmanager, "selection", lambda record=None: ("gui", "one"))
    monkeypatch.setattr(envmanager, "installed_envs", lambda: [])
    return registry, home, base, venv


def test_windows_opens_sme_files_with_the_installed_launcher(windows):
    registry, home, base, _ = windows
    assert associate.register() is True
    assert registry.value(COMMAND) == (
        f'"{os.path.join(str(base), "pythonw.exe")}" "{os.path.join(str(home), "launch.py")}" "%1"'
    )
    assert registry.value(EXTENSION) == "PySME-GUI.sme"
    assert registry.value(EXTENSION + r"\OpenWithProgids", "PySME-GUI.sme") == ""
    assert all(root == "user" for root, _ in registry.keys)
    assert associate.register() is False


def test_windows_keeps_the_program_the_user_already_has(windows):
    registry = windows[0]
    registry.keys[("user", EXTENSION)] = {"": "Other.sme"}
    assert associate.register() is True
    assert registry.value(EXTENSION) == "Other.sme"
    assert registry.value(EXTENSION + r"\OpenWithProgids", "PySME-GUI.sme") == ""


def test_windows_writes_nothing_over_a_program_installed_for_everyone(windows):
    registry = windows[0]
    registry.keys[("machine", EXTENSION)] = {"": "Company.sme"}
    assert associate.register() is False
    assert list(registry.keys) == [("machine", EXTENSION)]


def test_windows_uses_only_a_python_of_the_app(windows, tmp_path):
    registry, _, _, venv = windows
    elsewhere = tmp_path / "their python"
    elsewhere.mkdir()
    (elsewhere / "pythonw.exe").write_bytes(b"")
    (venv / "pyvenv.cfg").write_text(f"home = {elsewhere}\n", encoding="utf-8")
    assert associate.register() is False and registry.keys == {}


def test_the_uninstallers_name_what_is_registered():
    windows_script = read(os.path.join(REPO, "windows", "install.ps1")).decode()
    linux_script = read(os.path.join(REPO, "linux", "install.sh")).decode()
    assert f'$name = "{associate.PROG_ID}"' in windows_script
    assert f"packages/{associate.MIME_PACKAGE}" in linux_script
