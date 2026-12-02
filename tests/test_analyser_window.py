from contextlib import contextmanager
import json
import os
import stat
import sys
from tkinter import filedialog, messagebox
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from scyseqtools import applicationmenu
from scyseqtools.analyser import analyser
from scyseqtools.analyser.analyser import Application, _discover_cdx_files, _load_codix_appstate


@pytest.fixture
def framework_files(tmp_path):
    reference = {
        "version": "0.9",
        "media": "reference.mp4",
        "times": [0, 1000],
        "code": {"codes": {"Gaze": ["Away", "Task"], "Speech": ["Silent", "Speaking"]}},
        "data": {"Room": {"Gaze": [1], "Speech": [0]}, "Observer": {"Gaze": [0]}},
    }
    (tmp_path / "reference.cdx").write_text(json.dumps(reference), encoding="utf-8")

    def load_pair(**changes):
        candidate = {**reference, **changes}
        (tmp_path / "candidate.cdx").write_text(json.dumps(candidate), encoding="utf-8")
        return _load_codix_appstate(tmp_path, ("reference.cdx", "candidate.cdx"))

    return reference, load_pair


@pytest.mark.parametrize(("sites", "difference"), [
    (("Room",), "missing site 'Observer'"),
    (("Room", "Observer", "Outside"), "unexpected site 'Outside'"),
    (("room", "Observer"), "missing site 'Room', unexpected site 'room'"),
])
def test_load_rejects_different_sites(framework_files, sites, difference):
    reference, load_pair = framework_files
    data = {site: reference["data"].get(site, reference["data"]["Room"]) for site in sites}
    with pytest.raises(ValueError) as error:
        load_pair(data=data)
    assert "candidate.cdx" in str(error.value) and "reference.cdx" in str(error.value)
    assert difference in str(error.value)


@pytest.mark.parametrize(("categories", "difference"), [
    (("Gaze",), "missing category 'Speech'"),
    (("Gaze", "Speech", "Movement"), "unexpected category 'Movement'"),
    (("gaze", "Speech"), "missing category 'Gaze', unexpected category 'gaze'"),
])
def test_load_rejects_different_categories_at_a_site(framework_files, categories, difference):
    reference, load_pair = framework_files
    data = {**reference["data"], "Room": {category: [0] for category in categories}}
    codes = {**reference["code"]["codes"], "Movement": ["Still"], "gaze": ["Away", "Task"]}
    with pytest.raises(ValueError) as error:
        load_pair(data=data, code={"codes": codes})
    assert "Site 'Room'" in str(error.value)
    assert difference in str(error.value)


@pytest.mark.parametrize("labels", [["Away", "Elsewhere"], ["Task", "Away"], ["Away", "Task", "Other"]])
def test_load_rejects_different_state_labels(framework_files, labels):
    reference, load_pair = framework_files
    codes = {**reference["code"]["codes"], "Gaze": labels}
    with pytest.raises(ValueError, match="State labels differ at site 'Room', category 'Gaze'") as error:
        load_pair(code={"codes": codes})
    assert "Expected ('Away', 'Task')" in str(error.value)
    assert f"Found {tuple(labels)!r}" in str(error.value)


def test_load_accepts_the_same_framework_in_a_different_order(framework_files):
    _, load_pair = framework_files
    state = load_pair(
        media="different.mp4", times=[500, 700, 1500],
        data={"Observer": {"Gaze": [0, 1]}, "Room": {"Speech": [0, 1], "Gaze": [1, 0]}},
    )
    assert state["files"] == ["reference.cdx", "candidate.cdx"]
    assert state["sites"] == ["Room", "Observer"]
    assert state["codes"] == {"Room": ["Gaze", "Speech"], "Observer": ["Gaze"]}
    assert state["metadata"]["candidate.cdx"]["times"] == [500, 700, 1500]
    assert len(state["data"]["candidate.cdx"]["Room"]["Gaze"]) == 2


def test_load_checks_a_framework_with_no_sites(tmp_path, framework_files):
    empty = {"version": "0.9", "code": {"codes": {}}, "data": {}}
    (tmp_path / "empty.cdx").write_text(json.dumps(empty), encoding="utf-8")
    assert _load_codix_appstate(tmp_path, ("empty.cdx",))["data"] == {"empty.cdx": {}}
    with pytest.raises(ValueError, match="unexpected site"):
        _load_codix_appstate(tmp_path, ("empty.cdx", "reference.cdx"))


def test_get_directory_lists_project_recordings_or_scans_the_chosen_folder(monkeypatch, tmp_path):
    project_dir = tmp_path / "project"
    data_dir = project_dir / "data"
    recordings = [
        "first.cdx",
        "Participant A/Visit 1/Rater 1/baseline.cdx",
        "Participant A/Visit 1/Rater 2/baseline.CDX",
        "Participant A/Visit 2/Rater 1/follow-up.cdx",
        "Participant B/Visit 1/Rater 1/baseline.cdx",
        "second.CDX",
    ]
    for name in reversed(recordings + ["Participant A/report.html", "Participant B/original.jod"]):
        path = data_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    (project_dir / "outside-data.cdx").touch()

    standalone_dir = tmp_path / "standalone"
    (standalone_dir / "folder.cdx").mkdir(parents=True)
    (standalone_dir / "folder.cdx" / "report.html").touch()
    (standalone_dir / "data").touch()
    (standalone_dir / "recording.cdx").touch()

    rater_dir = data_dir / "Participant A" / "Visit 1" / "Rater 2"
    selections = [
        (project_dir, data_dir, recordings),
        (data_dir, data_dir, recordings),
        (rater_dir, rater_dir, ["baseline.CDX"]),
        (standalone_dir, standalone_dir, ["recording.cdx"]),
    ]
    choose_directory = Mock(side_effect=[str(chosen) for chosen, _, _ in selections])
    monkeypatch.setattr(filedialog, "askdirectory", choose_directory)
    app = Mock(spec=["ddir", "available", "_clear_file_preview", "_clear_loaded_files"])

    for chosen, recording_root, filenames in selections:
        Application.get_directory(app)
        app.available.setlist.assert_called_with(filenames)
        app.ddir.set.assert_called_with(str(chosen))
        assert app._available_directory == str(recording_root)

    assert choose_directory.call_args.kwargs["title"] == "Choose project directory"
    assert app._clear_file_preview.call_count == len(selections)


def test_cancelled_or_failed_directory_scan_keeps_the_current_tree(monkeypatch, tmp_path):
    original = str(tmp_path)
    choose_directory = Mock(side_effect=["", str(tmp_path / "missing")])
    monkeypatch.setattr(filedialog, "askdirectory", choose_directory)
    error = Mock()
    monkeypatch.setattr(messagebox, "showerror", error)
    app = Mock(spec=["ddir", "available", "_clear_file_preview", "_clear_loaded_files"])
    app.ddir.get.return_value = original
    app._chosen_directory = original
    app._available_directory = str(tmp_path / "data")

    Application.get_directory(app)
    error.assert_not_called()
    Application.get_directory(app)
    error.assert_called_once()
    assert app._chosen_directory == original
    assert app._available_directory == str(tmp_path / "data")
    app.ddir.set.assert_not_called()
    app.available.setlist.assert_not_called()
    app._clear_file_preview.assert_not_called()
    app._clear_loaded_files.assert_not_called()


def test_discovery_skips_directory_symlinks(tmp_path):
    data_dir = tmp_path / "data"
    outside = tmp_path / "outside"
    data_dir.mkdir()
    outside.mkdir()
    (data_dir / "real.cdx").touch()
    (outside / "other.cdx").touch()
    try:
        (data_dir / "external").symlink_to(outside, target_is_directory=True)
        (data_dir / "loop").symlink_to(data_dir, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Directory symlinks are unavailable: {error}")

    assert list(_discover_cdx_files(data_dir)) == ["real.cdx"]


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions use Windows file attributes")
def test_discovery_prunes_windows_junction_entries(monkeypatch, tmp_path):
    linked_directory = tmp_path / "junction"
    linked_directory.mkdir()
    (linked_directory / "linked.cdx").touch()
    (tmp_path / "real.cdx").touch()
    junction = Mock(path=str(linked_directory))
    junction.name = linked_directory.name
    junction.is_dir.return_value = True
    junction.stat.return_value.st_reparse_tag = stat.IO_REPARSE_TAG_MOUNT_POINT

    @contextmanager
    def scandir(path):
        with os.scandir(path) as entries:
            yield [junction if entry.name == linked_directory.name else entry for entry in entries]

    monkeypatch.setattr(analyser, "os", SimpleNamespace(name="nt", scandir=scandir))
    assert list(_discover_cdx_files(tmp_path)) == ["real.cdx"]


@pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="Tk window tests require a display",
)
def test_window_title_and_help_menu(monkeypatch, capsys):
    open_tab = Mock(return_value=True)
    monkeypatch.setattr(applicationmenu.webbrowser, "open_new_tab", open_tab)
    # Tcl caches Windows standard handles for the interpreter's lifetime.
    with capsys.disabled():
        app = Application()
    try:
        assert app.title() == "scyseqtools"
        assert app.notebook.getcurselection() == "Configuration"
        menu_bar = app.nametowidget(app.cget("menu"))
        assert menu_bar.entrycget(0, "label") == "Help"

        app.notebook.selectpage("Kappa")
        app.update_idletasks()
        assert app.notebook.getcurselection() == "Kappa"
        assert app.nametowidget(app.cget("menu")) is menu_bar

        help_menu = app.nametowidget(menu_bar.entrycget("Help", "menu"))
        assert help_menu.index("end") == 1
        assert help_menu.entrycget(0, "label") == "Report issue"
        assert help_menu.entrycget(1, "label") == "About"
        help_menu.invoke(0)
        help_menu.invoke(1)
        assert open_tab.call_args_list == [
            call("https://github.com/scyseq-tools/scyseqtools/issues/new"),
            call("https://github.com/scyseq-tools/scyseqtools#readme"),
        ]
    finally:
        app.destroy()
