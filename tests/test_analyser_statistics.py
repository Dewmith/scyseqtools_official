import csv
from itertools import product
import json
import os
import sys
from tkinter import filedialog, messagebox
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from scyseq.sequence import Alphabet, Sequence

from scyseqtools.analyser import save_dialog
from scyseqtools.analyser.analyser import Application, _load_codix_appstate
from scyseqtools.analyser.methods import write_codix_export
from scyseqtools.analyser.statistics import build_statistics_result
from scyseqtools.encoder.project import Selection


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=";"))


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
                    reason="Tk window tests require a display")
def test_statistics_exports_project_batch_and_reruns(managed_project, tmp_path, monkeypatch,
                                                    capsys, check_open_export):
    tracks = [("Participant", "action"), ("Participant", "gaze")]
    data_dir = managed_project.root / "data"
    expected = {}
    for session, rater in product(("S001", "S002"), ("R001", "R002")):
        selection = Selection("P001", session, rater)
        folder = managed_project.directory("data", selection)
        folder.mkdir(parents=True)
        filename, identity = managed_project.next_sequence(selection, folder)
        if (session, rater) == ("S002", "R002"):
            filename = "renamed recording.cdx"
        source = folder / filename
        values = [0, 0, 0, 1] if rater == "R001" else [0, 1, 1]
        action = Sequence(values, Alphabet(["Idle", "Using; tool"]))
        look = Sequence([1, 1, 0] if session == "S001" else [0, 0],
                        Alphabet(["Away", "At task", "Unknown"]))
        write_codix_export(source, {"Participant": {"action": action, "gaze": look},
                                    "Observer": {"action": action}},
                           {"project_context": identity})
        expected[source.relative_to(data_dir).as_posix()] = (session, rater, action, look)

    out = tmp_path / "exports"
    out.mkdir()
    choose = Mock(return_value=str(managed_project.root))
    errors = Mock()
    monkeypatch.setattr(filedialog, "askdirectory", choose)
    monkeypatch.setattr(messagebox, "showerror", errors)
    with capsys.disabled():
        app = Application()
    try:
        tool = app.statistics_tool
        assert tool.launch_button.instate(["disabled"])
        app.get_directory()
        for check in app.available.variables.values():
            check.set(True)
        app.load_file()
        app.notebook.selectpage("Statistics")
        app.update()

        choices = tool.tracks.component("listbox")
        assert choices.get(0, "end") == ("Participant → action", "Participant → gaze", "Observer → action")
        assert tool._selected_tracks() == tracks[:1]
        choices.selection_clear(0, "end")
        choices.event_generate("<<ListboxSelect>>")
        assert tool.launch_button.instate(["disabled"])
        choices.selection_set(0, 1)
        choices.event_generate("<<ListboxSelect>>")
        assert tool._selected_tracks() == tracks

        choose.return_value = str(out)
        tool.launch_button.invoke()
        errors.assert_not_called()
        result = tool.panel.result
        assert len(result.rows) == 8
        assert len(list(out.glob("*.csv"))) == 9
        combined, report = result.paths(out)
        check_open_export(tool.panel.footer, report)
        assert list(out.glob("*.html")) == [report]
        combined_rows = read_csv(combined)
        rows_by_state = {(row["Source file"], row["Site"], row["Code"], row["State"]): row
                         for row in combined_rows}
        assert len(combined_rows) == len(rows_by_state) == 20
        for filename, (session, rater, action, look) in expected.items():
            for (site, code), sequence in zip(tracks, (action, look), strict=True):
                path, = out.glob(f"P001_{session}_{rater}_seq-001_{site}_{code}_statistics_*.csv")
                individual, = read_csv(path)
                fields = {"Source file": filename, "Participant": "P001", "Session": session,
                          "Rater": rater, "Take": "1", "Site": site, "Code": code,
                          "Observation count": str(len(sequence))}
                for label, frequency in zip(sequence.alphabet.svals, sequence.frequency(), strict=True):
                    row = rows_by_state[filename, site, code, label]
                    assert row == {**fields, "State": label, "Frequency": str(frequency)}
                    assert float(individual[f"Frequency ({label})"]) == float(frequency)
                assert {field: individual[field] for field in fields} == fields

        before = {path.name: path.read_bytes() for path in out.iterdir()}
        reject = Mock(return_value=SimpleNamespace(result=None))
        monkeypatch.setattr(save_dialog, "_SaveConflictDialog", reject)
        tool.launch_button.invoke()
        rerun = tool.panel.result
        assert rerun is not result and tool.panel.footer.pending
        assert rerun.output_groups(out) == result.output_groups(out)
        assert {path.name: path.read_bytes() for path in out.iterdir()} == before
        reject.assert_called_once()

        def replace(parent, filenames, existing, destinations, rename):
            assert existing and destinations
            return SimpleNamespace(result=destinations)

        monkeypatch.setattr(save_dialog, "_SaveConflictDialog", replace)
        assert tool.panel.footer.export()
        assert read_csv(combined) == combined_rows
        assert {path.name for path in out.iterdir()} == before.keys()

        app.selected.variables[next(iter(expected))].set(True)
        app.remove_selected_files()
        assert tool._selected_tracks() == tracks
        assert tool.panel.result is rerun
        choose.return_value = ""
        tool.launch_button.invoke()
        assert tool.panel.result.filename != rerun.filename
        assert len(tool.panel.result.additional_tables) == 6
        errors.assert_not_called()
    finally:
        app.destroy()


def test_statistics_uses_original_legacy_paths_and_keeps_unknown_fields_blank(tmp_path):
    files = ["Participant/Visit one/Rater one/recording.cdx", "Participant/Visit two/Rater one/recording.cdx"]
    tracks = [("Room", "Action")]
    record = {"data": {"Room": {"Action": {"seq": [0, 1, 0, 0], "dico": {"0": "a\rb", "1": "c"}}}}}
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(record), encoding="utf-8")
    state = _load_codix_appstate(tmp_path, files)
    result = build_statistics_result(files, state["data"], tracks, metadata=state["metadata"],
                                     source_dir=state["source_dir"])
    names = {table.filename for table in result.additional_tables}
    assert len(names) == 2
    assert all("recording_Room_Action_statistics_" in name for name in names)
    result.write(tmp_path)
    combined, _ = result.paths(tmp_path)
    rows = read_csv(combined)
    assert [row["Source file"] for row in rows] == [files[0], files[0], files[1], files[1]]
    assert all(row[field] == "" for row in rows for field in ("Participant", "Session", "Rater", "Take"))
    assert [row["State"] for row in rows] == ["a\rb", "c", "a\rb", "c"]
    assert [row["Frequency"] for row in rows] == ["0.75", "0.25", "0.75", "0.25"]

    other_folder = build_statistics_result(files, state["data"], tracks, source_dir=tmp_path / "other")
    assert result.filename != other_folder.filename
    assert names.isdisjoint(table.filename for table in other_folder.additional_tables)


def test_statistics_distinguishes_takes_copies_and_colliding_track_labels():
    files = ["first.cdx", "copy.cdx", "second take.cdx"]
    tracks = [("Room", "A/B"), ("Room", "A?B")]
    empty = Sequence(np.array([], dtype=np.uint32), Alphabet(["a", "b"]))
    data = {name: {"Room": {code: empty for _, code in tracks}} for name in files}
    identity = {"project_id": "project", "participant_id": "P001", "session_id": "S001",
                "rater_id": "R001", "sequence_number": 1}
    metadata = {name: {"project_context": dict(identity, sequence_number=2 if index == 2 else 1)}
                for index, name in enumerate(files)}
    result = build_statistics_result(files, data, tracks, metadata=metadata)
    names = {table.filename for table in result.additional_tables}
    assert len(names) == 6
    assert sum("_seq-001_Room_A_B_statistics_" in name for name in names) == 4
    assert sum("_seq-002_Room_A_B_statistics_" in name for name in names) == 2
    assert result.csv_lines()[1].endswith(";0;a;nan\n")

    repeat = build_statistics_result(files[::-1], data, tracks[::-1], metadata=metadata)
    assert result.filename == repeat.filename
    assert names == {table.filename for table in repeat.additional_tables}
    subset = build_statistics_result(files, data, tracks[:1], metadata=metadata)
    assert result.filename != subset.filename
