import csv
import json
import math
import os
import sys
from unittest.mock import Mock

import pytest
from scyseq.sequence import Sequence

from scyseqtools.analyser import influence
from scyseqtools.analyser.analyser import Application


@pytest.fixture
def recordings():
    pairs = [
        ([0, 0, 1, 1, 0, 1], [0, 1, 2, 0, 1, 0]),
        ([1, 0, 1, 0], [2, 1, 0, 2]),
    ]
    return {
        f"recording-{index}.cdx": {
            "Observer": {"Action": Sequence(source, ["idle", "active"])},
            "Patient": {"Movement": Sequence(target, ["X", "Y", "Z"]),
                        "Gaze": Sequence(source, ["A", "B"])},
            "Aidant": {"Gaze": Sequence(source, ["A", "B"])},
        }
        for index, (source, target) in enumerate(pairs, start=1)
    }


def build_result(recordings, lag=2, *, metadata=None):
    return influence.build_influence_result(
        list(recordings), recordings, "Aidant", "Gaze", "Patient", "Movement",
        lag, metadata=metadata,
    )


def test_influence_rows_follow_loaded_file_and_source_alphabet_order(recordings):
    first, second = recordings
    result = influence.build_influence_result(
        [second, first], recordings, "Aidant", "Gaze", "Patient", "Movement", 2,
        metadata={first: {"times": [0, 500, 1000, 1500, 2000, 2500, 3000]}},
    )

    assert result.headers == [
        "Filename", "Source site", "Source code", "Target site", "Target code",
        "Lag (samples)", "Source state",
        "Future target (X)", "Future target (Y)", "Future target (Z)",
    ]
    assert result.rows == [
        [second, "Aidant", "Gaze", "Patient", "Movement", 2, "A", 0.0, 0.0, 1.0],
        [second, "Aidant", "Gaze", "Patient", "Movement", 2, "B", 1.0, 0.0, 0.0],
        [first, "Aidant", "Gaze", "Patient", "Movement", 2, "A", 0.5, 0.0, 0.5],
        [first, "Aidant", "Gaze", "Patient", "Movement", 2, "B", 0.5, 0.5, 0.0],
    ]


def test_reversing_tracks_recomputes_direction(recordings):
    filename = next(iter(recordings))
    result = influence.build_influence_result(
        [filename], recordings, "Patient", "Movement", "Aidant", "Gaze", 2,
    )

    assert result.headers[-3:] == ["Source state", "Future target (A)", "Future target (B)"]
    assert result.rows == [
        [filename, "Patient", "Movement", "Aidant", "Gaze", 2, "X", 0.0, 1.0],
        [filename, "Patient", "Movement", "Aidant", "Gaze", 2, "Y", 0.0, 1.0],
        [filename, "Patient", "Movement", "Aidant", "Gaze", 2, "Z", 1.0, 0.0],
    ]
    assert result.filename.startswith("influence_Patient_Movement_to_Aidant_Gaze_lag_2_samples_")


def test_influence_defaults_distinguish_batches_and_lags(recordings):
    name = build_result(recordings).filename
    first = next(iter(recordings))
    assert name != build_result({first: recordings[first]}).filename
    assert name != build_result(recordings, lag=1).filename


def test_longest_valid_lag_keeps_undefined_source_probabilities(recordings):
    result = build_result(recordings, lag=3)

    assert result.rows[-2][6] == "A"
    assert all(math.isnan(value) for value in result.rows[-2][7:])
    assert result.rows[-1][6:] == ["B", 0.0, 0.0, 1.0]
    assert result.csv_lines()[-2].endswith(";A;nan;nan;nan\n")


@pytest.mark.parametrize("lag", [4, 5])
def test_lag_must_be_shorter_than_every_recording(recordings, lag, monkeypatch):
    compute = Mock()
    monkeypatch.setattr(influence, "influence_probability_matrix", compute)
    with pytest.raises(ValueError, match=r"recording-2\.cdx: .*shorter than the 4 paired observations"):
        build_result(recordings, lag=lag)
    compute.assert_not_called()


@pytest.mark.parametrize("lag", [0, -1, 1.5, "invalid", True])
def test_influence_requires_a_positive_integer(recordings, lag):
    with pytest.raises(ValueError, match="positive whole number"):
        build_result(recordings, lag=lag)


@pytest.mark.parametrize(("problem", "message"), [
    ("missing", "Missing site/code Patient/Movement"),
    ("length", "same number of observations"),
    ("empty", "must have observations"),
    ("timestamps", "strictly increasing"),
])
def test_invalid_recording_pair_prevents_calculation(recordings, problem, message, monkeypatch):
    filename = list(recordings)[1]
    patient = recordings[filename]["Patient"]
    metadata = {}
    if problem == "missing":
        del patient["Movement"]
    elif problem == "length":
        patient["Movement"] = patient["Movement"][:3]
    elif problem == "empty":
        patient["Movement"] = patient["Movement"][:0]
    else:
        metadata[filename] = {"times": [0, 500, 500, 1500]}

    compute = Mock()
    monkeypatch.setattr(influence, "influence_probability_matrix", compute)
    with pytest.raises(ValueError, match=message) as error:
        build_result(recordings, metadata=metadata)
    assert filename in str(error.value)
    compute.assert_not_called()


def test_influence_filename_sanitizes_track_names(recordings):
    filename, sites = next(iter(recordings.items()))
    data = {filename: {"Aidant/1": {"Gaze:front": sites["Aidant"]["Gaze"]},
                      "Patient?2": sites["Patient"]}}
    result = influence.build_influence_result(
        [filename], data, "Aidant/1", "Gaze:front", "Patient?2", "Movement", 2,
    )

    assert result.filename.startswith("influence_Aidant_1_Gaze_front_to_Patient_2_Movement_lag_2_samples_")
    assert result.rows[0][1:6] == ["Aidant/1", "Gaze:front", "Patient?2", "Movement", 2]


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
                    reason="Tk window tests require a display")
def test_influence_tab_selects_tracks_validates_lag_and_exports(
    recordings, tmp_path, monkeypatch, capsys, check_open_export,
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    first, second = recordings
    for filename, sites in recordings.items():
        record = {
            "version": "0.9",
            "code": {"codes": {code: list(seq.alphabet.svals) for codes in sites.values()
                               for code, seq in codes.items()}},
            "data": {site: {code: seq.ivals.tolist() for code, seq in codes.items()}
                     for site, codes in sites.items()},
        }
        if filename == first:
            record["times"] = [0, 500, 1000, 1500, 2000, 2500]
        (data_dir / filename).write_text(json.dumps(record), encoding="utf-8")

    choose_folder = Mock(return_value=str(tmp_path))
    show_error = Mock()
    monkeypatch.setattr("tkinter.filedialog.askdirectory", choose_folder)
    monkeypatch.setattr("tkinter.messagebox.showerror", show_error)
    with capsys.disabled():
        app = Application()
    try:
        tool = app.influence_probability_tool
        assert tool.lag_samples.get() == "1"
        assert tool.launch_button.instate(["disabled"])
        app.get_directory()
        app.available.variables[first].set(True)
        app.load_file()
        app.notebook.selectpage("Influence Probability")
        app.update()

        def select(selector, value):
            widget = selector.component("listbox")
            widget.selection_clear(0, "end")
            if value is not None:
                widget.selection_set(widget.get(0, "end").index(value))
            widget.event_generate("<<ListboxSelect>>")
            app.update()

        for role, site, code in [("Source", tool.source_site, tool.source_code),
                                 ("Target", tool.target_site, tool.target_code)]:
            assert site.component("hull").master.cget("text") == role
            assert site.component("label").cget("text") == "Site"
            assert code.component("label").cget("text") == "Code"
        assert tool.source_site.getcurselection() == ("Aidant",)
        assert tool.target_site.getcurselection() == ("Patient",)
        assert tool.source_code.getcurselection() == tool.target_code.getcurselection() == ("Gaze",)
        select(tool.target_code, None)
        assert tool.launch_button.instate(["disabled"])
        select(tool.target_code, "Movement")
        select(tool.source_site, "Observer")
        assert tool.source_code.component("listbox").get(0, "end") == ("Action",)
        assert tool.target_code.getcurselection() == ("Movement",)
        select(tool.source_site, "Patient")
        assert tool.launch_button.instate(["disabled"])
        assert "different sites" in tool.status["text"]
        select(tool.source_site, "Aidant")

        app.available.variables[second].set(True)
        app.load_file()
        assert tool.source_code.getcurselection() == ("Gaze",)
        assert tool.target_code.getcurselection() == ("Movement",)
        for value in ("", "word", "1.5", "0", "-2"):
            tool.lag_samples.set(value)
            assert tool.launch_button.instate(["disabled"])
            assert "positive whole number" in tool.status["text"]

        choose_folder.reset_mock()
        tool.lag_samples.set("4")
        assert tool.launch_button.instate(["!disabled"])
        tool.launch_button.invoke()
        show_error.assert_called_once()
        assert second in show_error.call_args.args[1]
        choose_folder.assert_not_called()
        assert tool.footer.result is None

        show_error.reset_mock()
        tool.lag_samples.set("2")
        tool.launch_button.invoke()
        show_error.assert_not_called()
        destination = tmp_path / tool.footer.result.filename
        assert destination.name.startswith("influence_Aidant_Gaze_to_Patient_Movement_lag_2_samples_")
        with destination.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter=";"))
        assert [(row["Filename"], row["Source state"]) for row in rows] == [
            (first, "A"), (first, "B"), (second, "A"), (second, "B"),
        ]
        assert {(row["Source site"], row["Source code"], row["Target site"], row["Target code"],
                 row["Lag (samples)"]) for row in rows} == {
            ("Aidant", "Gaze", "Patient", "Movement", "2"),
        }
        assert [[float(row[f"Future target ({state})"]) for state in "XYZ"] for row in rows] == [
            [0.5, 0.0, 0.5], [0.5, 0.5, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0],
        ]
        report = destination.with_suffix(".html")
        html = report.read_text(encoding="utf-8")
        for label in ("Source state", "Future target (Z)", "Lag (samples)"):
            assert f'<th scope="col">{label}</th>' in html
        assert '<td data-heading="Future target (Z)">0.5</td>' in html
        check_open_export(tool.footer, report)

        app.selected.variables[second].set(True)
        app.remove_selected_files()
        assert tool.source_code.getcurselection() == ("Gaze",)
        assert tool.target_code.getcurselection() == ("Movement",)
        assert tool.lag_samples.get() == "2"
    finally:
        app.destroy()
