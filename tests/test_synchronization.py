import csv
import json
import os
import sys
from unittest.mock import Mock

import pytest
from scyseq.information import mutual_information
from scyseq.recurrence import mcr, synchronization_likelihood
from scyseq.sequence import Sequence

from scyseqtools.analyser.analyser import Application
from scyseqtools.analyser.synchronization import (
    build_synchronization_table, synchronization_filename,
)


@pytest.fixture
def recordings():
    pairs = [
        ([0, 0, 1, 1, 0, 1], [0, 1, 2, 0, 1, 0]),
        ([1, 0, 1, 0, 1, 0], [2, 1, 0, 2, 1, 0]),
    ]
    return {
        f"recording-{index}.cdx": {
            "Observer": {"Action": Sequence(source, ["idle", "active"])},
            "Patient": {"Movement": Sequence(target, ["still", "turn", "walk"]),
                        "Gaze": Sequence([0, 1, 1, 0, 1, 0], ["away", "task"])},
            "Aidant": {"Speech": Sequence(target, ["quiet", "talk", "other"]),
                       "Gaze": Sequence(source, ["away", "task"])},
        }
        for index, (source, target) in enumerate(pairs, start=1)
    }


def test_synchronization_uses_ordered_tracks_within_each_file(recordings):
    files = list(recordings)
    metadata = {files[0]: {"times": [0, 500, 1000, 1500, 2000, 2500, 3000]}}
    headers, rows = build_synchronization_table(
        files, recordings, "Aidant", "Patient", "Gaze", "Movement", metadata=metadata)
    _, reversed_rows = build_synchronization_table(
        files, recordings, "Patient", "Aidant", "Movement", "Gaze", metadata=metadata)

    assert headers == ["Filename", "Source site", "Source code", "Target site", "Target code",
                       "SLH", "MI", "Dir"]
    assert len(rows) == len(reversed_rows) == len(files)
    for file, row, reversed_row in zip(files, rows, reversed_rows):
        assert row[:5] == [file, "Aidant", "Gaze", "Patient", "Movement"]
        assert reversed_row[:5] == [file, "Patient", "Movement", "Aidant", "Gaze"]
        source, target = recordings[file]["Aidant"]["Gaze"], recordings[file]["Patient"]["Movement"]
        assert row[5:] == pytest.approx([
            synchronization_likelihood(source, target),
            mutual_information(source, target),
            mcr(source, target) - mcr(target, source),
        ])
        assert reversed_row[5:7] == pytest.approx(row[5:7])
        assert reversed_row[-1] == pytest.approx(-row[-1])
    assert rows[0][-1] == pytest.approx(2 / 9)


def test_shared_code_keeps_its_calculation_and_filename(recordings):
    files = list(recordings)
    _, rows = build_synchronization_table(files, recordings, "Aidant", "Patient", code="Gaze")
    for file, row in zip(files, rows):
        source = recordings[file]["Aidant"]["Gaze"]
        target = recordings[file]["Patient"]["Gaze"]
        assert row[:5] == [file, "Aidant", "Gaze", "Patient", "Gaze"]
        assert row[5:] == pytest.approx([
            synchronization_likelihood(source, target),
            mutual_information(source, target),
            mcr(source, target) - mcr(target, source),
        ])
    assert synchronization_filename("Aidant", "Patient", "Gaze", "Gaze").startswith(
        "Aidant_Gaze_to_Patient_Gaze_synchronization_")
    assert synchronization_filename("Aidant", "Patient", "Gaze", "Movement").startswith(
        "Aidant_Gaze_to_Patient_Movement_synchronization_")


def test_synchronization_defaults_distinguish_batches_and_track_roles(recordings):
    files = list(recordings)
    name = synchronization_filename("Aidant", "Patient", "Gaze", "Movement", files=files)
    assert name != synchronization_filename("Aidant", "Patient", "Gaze", "Movement", files=files[:1])
    assert name != synchronization_filename("Patient", "Aidant", "Movement", "Gaze", files=files)
    assert name == synchronization_filename("Aidant", "Patient", "Gaze", "Movement", files=files[::-1])


@pytest.mark.parametrize(("problem", "message"), [
    ("missing", "Missing site/code Patient/Gaze"),
    ("length", "same number of observations"),
    ("empty", "must have observations"),
    ("single", "at least two paired observations"),
    ("alphabet", "matching state labels in the same order"),
    ("timestamps", "strictly increasing"),
])
def test_invalid_pair_identifies_the_recording(recordings, problem, message):
    files = list(recordings)
    invalid = recordings[files[1]]
    metadata = {}
    if problem == "missing":
        del invalid["Patient"]["Gaze"]
    elif problem == "length":
        invalid["Patient"]["Gaze"] = invalid["Patient"]["Gaze"][:2]
    elif problem in ("empty", "single"):
        length = int(problem == "single")
        for site in ("Aidant", "Patient"):
            invalid[site]["Gaze"] = invalid[site]["Gaze"][:length]
    elif problem == "alphabet":
        invalid["Patient"]["Gaze"] = Sequence([0, 1, 1, 0, 1, 0], ["task", "away"])
    else:
        metadata[files[1]] = {"times": [0, 0, 1000, 1500, 2000, 2500]}

    with pytest.raises(ValueError, match=message) as error:
        build_synchronization_table(files, recordings, "Aidant", "Patient", "Gaze",
                                    metadata=metadata)
    assert files[1] in str(error.value)


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
                    reason="Tk window tests require a display")
def test_synchronization_selects_and_exports_from_loaded_recordings(
    recordings, tmp_path, monkeypatch, capsys, check_open_export,
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for file, sites in recordings.items():
        record = {
            "version": "0.9",
            "times": [0, 500, 1000, 1500, 2000, 2500],
            "code": {"codes": {code: list(seq.alphabet.svals) for codes in sites.values()
                               for code, seq in codes.items()}},
            "data": {site: {code: seq.ivals.tolist() for code, seq in codes.items()}
                     for site, codes in sites.items()},
        }
        (data_dir / file).write_text(json.dumps(record), encoding="utf-8")

    choose_folder = Mock(return_value=str(tmp_path))
    show_error = Mock()
    monkeypatch.setattr("tkinter.filedialog.askdirectory", choose_folder)
    monkeypatch.setattr("tkinter.messagebox.showerror", show_error)
    with capsys.disabled():
        app = Application()
    try:
        tool = app.synchronization_tool
        assert tool.launch_button.instate(["disabled"])
        assert tool.footer.export_button.instate(["disabled"])
        app.get_directory()
        for variable in app.available.variables.values():
            variable.set(True)
        app.load_file()
        app.notebook.selectpage("Synchronization")
        app.update()

        def select(selector, value):
            widget = selector.component("listbox")
            widget.selection_clear(0, "end")
            widget.selection_set(widget.get(0, "end").index(value))
            widget.event_generate("<<ListboxSelect>>")
            app.update()

        assert tool.source_site.getcurselection() == ("Aidant",)
        assert tool.target_site.getcurselection() == ("Patient",)
        assert tool.source_code.getcurselection() == tool.target_code.getcurselection() == ("Gaze",)
        select(tool.target_code, "Movement")
        select(tool.source_site, "Observer")
        assert tool.source_code.component("listbox").get(0, "end") == ("Action",)
        assert tool.target_code.getcurselection() == ("Movement",)
        select(tool.source_site, "Patient")
        assert tool.launch_button.instate(["disabled"])
        assert "different sites" in tool.status["text"]
        select(tool.source_site, "Aidant")
        select(tool.source_code, "Gaze")
        assert tool.launch_button.instate(["!disabled"])

        tool.launch_button.invoke()
        show_error.assert_not_called()
        destination = tmp_path / synchronization_filename(
            "Aidant", "Patient", "Gaze", "Movement", files=tool.selected_files,
            metadata=tool.metadata, source_dir=tool.source_dir,
        )
        with destination.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter=";"))
        assert [row["Filename"] for row in rows] == list(recordings)
        assert {(row["Source site"], row["Source code"], row["Target site"], row["Target code"])
                for row in rows} == {("Aidant", "Gaze", "Patient", "Movement")}
        assert float(rows[0]["Dir"]) == pytest.approx(2 / 9)
        check_open_export(tool.footer, destination.with_suffix(".html"))

        app.selected.variables[next(iter(recordings))].set(True)
        app.remove_selected_files()
        assert tool.source_code.getcurselection() == ("Gaze",)
        assert tool.target_code.getcurselection() == ("Movement",)

        tool.update_state({"files": ["one.cdx"], "data": {"one.cdx": {
            "Aidant": recordings[next(iter(recordings))]["Aidant"],
        }}})
        assert tool.launch_button.instate(["disabled"])
        assert "requires two sites" in tool.status["text"]
    finally:
        app.destroy()
