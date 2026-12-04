"""Where model data is kept: PySME's own configuration file, changed with care."""

import json
import os

import pytest
from pysme.config import Config

from pysme_gui import datadir, report
from pysme_gui.server import create_server
from pysme_gui.session import UserError
from test_server_and_env import request, server  # noqa: F401 (a fixture)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A user folder of its own: the real ~/.sme is not touched."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    (tmp_path / ".sme").mkdir()
    return tmp_path


def write(home, data):
    (home / ".sme" / "config.json").write_text(
        data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def read(home):
    return json.loads((home / ".sme" / "config.json").read_text(encoding="utf-8"))


def test_without_a_file_the_default_is_shown(home):
    found = datadir.describe()
    assert found["folder"] == "~/.sme" and found["default"] and found["problem"] is None


def test_a_chosen_folder_is_what_pysme_reads_and_the_rest_is_kept(home):
    before = {"data.file_server": "https://example.org", "data.hlineprof": "~/.sme/hlineprof",
              "data.atmospheres": "~/.sme/atmospheres", "mine": [1, 2]}
    write(home, before)
    folder = home / "模型 data"                         # a space and Chinese
    datadir.choose(str(folder))
    assert (folder / "atmospheres").is_dir() and (folder / "nlte_grids").is_dir()
    config = Config()                                   # PySME's own reading
    for key, place in datadir.PLACES.items():
        assert config[key] == os.path.join(str(folder), *place.split("/"))
    # The line profiles stay: PySME needs them to be imported at all.
    assert read(home)["data.hlineprof"] == "~/.sme/hlineprof"
    assert read(home)["data.file_server"] == "https://example.org" and read(home)["mine"] == [1, 2]
    assert json.loads((home / ".sme" / "config.json.bak").read_text()) == before
    found = datadir.describe()
    assert found["folder"] == str(folder) and not found["default"] and found["problem"] is None


@pytest.mark.parametrize("back", [None, "", "~/.sme"])
def test_the_default_can_be_had_back(home, back):
    datadir.choose(str(home / "elsewhere"))
    datadir.choose(back)
    assert read(home)["data.nlte_grids"] == "~/.sme/nlte_grids"
    assert datadir.describe()["default"]


@pytest.mark.parametrize("folder, said", [
    ("relative/folder", "full path"),
    ("{home}/x/nlte_grids", "folder above"),
    ("{home}/no/such/place", "There is no folder"),
    ("{home}/a-file", "cannot be kept"),
])
def test_unsuitable_folders_change_nothing(home, folder, said):
    write(home, {"data.atmospheres": "~/.sme/atmospheres"})
    (home / "a-file").write_text("")
    with pytest.raises(UserError, match=said):
        datadir.choose(folder.format(home=home))
    assert read(home) == {"data.atmospheres": "~/.sme/atmospheres"}


def test_a_file_that_cannot_be_read_is_left_alone(home):
    write(home, "{ not json")
    assert "cannot be read" in datadir.describe()["problem"]
    with pytest.raises(UserError, match="left alone"):
        datadir.choose(str(home / "elsewhere"))
    assert (home / ".sme" / "config.json").read_text() == "{ not json"


def test_paths_set_one_by_one_are_shown_as_they_are(home):
    write(home, {"data.atmospheres": str(home / "a"), "data.nlte_grids": str(home / "b" / "grids")})
    (home / "a").mkdir()
    found = datadir.describe()
    assert found["folder"] is None and found["atmospheres"] == str(home / "a")
    assert str(home / "b" / "grids") in found["problem"] and str(home / "a") + "," not in found["problem"]


def test_a_folder_that_has_gone_is_said_at_once(home):
    datadir.choose(str(home / "disk"))
    os.rename(home / "disk", home / "unplugged")
    app, httpd, _ = create_server()
    httpd.server_close()
    assert "Model data folder not found" in app.session.notes[0]


def test_the_page_changes_and_opens_it(home, server, monkeypatch):  # noqa: F811
    app, base = server
    opened = []
    monkeypatch.setattr(report, "open_folder", opened.append)
    folder = str(home / "data")
    app._options = {"stale": True}

    status, body = request(base, "/api/settings/data", token=app.token, body={"folder": folder})
    assert status == 200 and json.loads(body)["model_data"]["folder"] == folder
    assert app._options is None                         # the grids are listed anew
    assert request(base, "/api/settings/data/open", token=app.token, body={})[0] == 200
    assert opened == [folder]

    monkeypatch.setattr(type(app.jobs), "running", property(lambda jobs: True))
    status, body = request(base, "/api/settings/data", token=app.token, body={"folder": None})
    assert status != 200 and b"Wait for the current run" in body
    assert datadir.describe()["folder"] == folder
