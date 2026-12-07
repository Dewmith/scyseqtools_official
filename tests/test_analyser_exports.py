import csv
import json
from types import SimpleNamespace

import pytest
from scyseq.sequence import Alphabet, Sequence

from scyseqtools.analyser import save_dialog, synchronization
from scyseqtools.analyser.methods import Method
from scyseqtools.analyser.symbolix import Symbolix


def sequence_records(file_count, site, code, values):
    return [
        {
            "filename": f"recording-{index}.cdx",
            "sitename": site,
            "codename": code,
            "sequence": Sequence(values, Alphabet(["absent", "present"])),
        }
        for index in range(file_count)
    ]


def launch_export(result, name, records, tmp_path, monkeypatch, *, existing=()):
    output_dir = tmp_path / "exports"
    output_dir.mkdir(exist_ok=True)
    for filename in existing:
        (output_dir / filename).write_text(f"original {filename}")
    monkeypatch.setattr(
        "scyseqtools.analyser.methods.tkinter.filedialog.askdirectory",
        lambda **kwargs: str(output_dir),
    )

    # Exercise the launch/save path without constructing the notebook widgets.
    method = Method.__new__(Method)
    method.name = name
    method.parent = SimpleNamespace(cwd=str(tmp_path))
    method.parameters = []
    method.method = lambda _: result
    method.selected_files = [record["filename"] for record in records]
    method.metadata = {
        record["filename"]: {
            "history": [["source date", f"observer {index}", "source note"]],
            "media": f"recording-{index}.mp4",
            "times": [0, 1000, 2000, 3000, 4000],
            "comments": [f"sample {index}", "", "", ""],
            "code": {"period": 1.0, "project": "export regression"},
        }
        for index, record in enumerate(records)
    }
    method.launch()
    return output_dir, method.metadata


def test_finish_codix_batch_only_after_all_conflicts_are_resolved(tmp_path, monkeypatch):
    records = sequence_records(3, "Aidant", "gaze", [0, 1, 0, 1])
    result = Symbolix().change_code(records, "recoded", [1, 0], ["present", "absent"])
    first, second, third = (export.filename for export in result.files)
    choices = iter(["rename", "cancel", "rename", "replace"])

    def conflict(parent, filenames, existing, replace, rename):
        choice = next(choices)
        if choice == "rename":
            assert filenames == (second,)
            with pytest.raises(ValueError, match="already in use"):
                rename(first)
            destinations = rename("alternative")
        else:
            assert filenames == (third,)
            destinations = replace if choice == "replace" else None
        return SimpleNamespace(result=destinations)

    monkeypatch.setattr(save_dialog, "_SaveConflictDialog", conflict)
    out, _ = launch_export(result, "change_code", records, tmp_path, monkeypatch,
                           existing=(second, third))
    assert {path.name: path.read_text() for path in out.iterdir()} == {
        second: f"original {second}", third: f"original {third}",
    }

    launch_export(result, "change_code", records, tmp_path, monkeypatch)
    assert (out / second).read_text() == f"original {second}"
    for index, filename in enumerate((first, "alternative.cdx", third)):
        assert json.loads((out / filename).read_text())["media"] == f"recording-{index}.mp4"


def test_synchronization_reports_its_renamed_path(tmp_path, monkeypatch):
    tool = synchronization.SynchronizationTool.__new__(synchronization.SynchronizationTool)
    tool.parent = SimpleNamespace(cwd=tmp_path)
    tool.selected_files, tool.gdata, tool.metadata = [], {}, {}
    tool.source_site, tool.target_site = "first", "second"
    tool.source_code, tool.target_code = "activity", "support"
    tool._selected_value = lambda choice: choice
    original = tmp_path / synchronization.synchronization_filename(
        "first", "second", "activity", "support")
    original.write_text("original")
    monkeypatch.setattr(synchronization.tkinter.filedialog, "askdirectory", lambda **kw: str(tmp_path))
    monkeypatch.setattr(synchronization, "build_synchronization_table",
                        lambda *args, **kwargs: (["Value"], [(42,)]))
    monkeypatch.setattr(save_dialog, "_SaveConflictDialog", lambda *args: SimpleNamespace(result=args[-1]("new")))
    messages = []
    monkeypatch.setattr(synchronization.tkinter.messagebox, "showinfo", lambda **kw: messages.append(kw["message"]))
    tool.launch()
    assert original.read_text() == "original"
    assert (tmp_path / "new.csv").read_text() == "Value\n42\n"
    assert messages == [str(tmp_path / "new.csv")]


@pytest.mark.parametrize("file_count", [1, 2, 3])
@pytest.mark.parametrize("operation", ["join", "change_code"])
def test_sequence_exports_write_every_file_with_source_metadata(
    operation, file_count, tmp_path, monkeypatch
):
    records = sequence_records(file_count, "Aidant", "gaze", [0, 1, 0, 1])
    analyser = Symbolix()
    if operation == "join":
        target_records = sequence_records(
            file_count, "Patient", "movement", [0, 0, 1, 1]
        )
        result = analyser.join(records, target_records)
        site, code = "Aidant+Patient", "gaze+movement"
    else:
        result = analyser.change_code(
            records, "recoded", [1, 0], ["present", "absent"]
        )
        site, code = "Aidant", "recoded"

    output_dir, metadata = launch_export(
        result, operation, records, tmp_path, monkeypatch
    )

    exported_files = sorted(output_dir.iterdir())
    assert len(exported_files) == file_count
    for index, path in enumerate(exported_files):
        assert path.suffix == ".cdx"
        assert path.name.startswith(f"recording-{index}_")
        record = json.loads(path.read_text(encoding="utf-8"))
        source = metadata[records[index]["filename"]]
        assert record["media"] == source["media"]
        assert record["times"] == source["times"]
        assert record["comments"] == source["comments"]
        assert record["history"][:-1] == source["history"]
        assert record["code"]["period"] == 1.0
        assert record["code"]["project"] == "export regression"
        assert record["code"]["sites"] == {site: [code]}
        values = record["data"][site][code]
        assert len(values) == 4
        if operation == "change_code":
            assert values == [1, 0, 1, 0]


@pytest.mark.parametrize("operation", ["join", "change_code"])
def test_sequence_exports_from_duplicate_nested_names_use_the_save_conflict_dialog(
    operation, tmp_path, monkeypatch
):
    records = sequence_records(2, "Aidant", "gaze", [0, 1, 0, 1])
    for index, record in enumerate(records, start=1):
        record["filename"] = f"P001/S001/Rater {index}/recording.cdx"

    analyser = Symbolix()
    if operation == "join":
        result = analyser.join(records, records)
        expected = "recording_Aidant-gaze_Aidant-gaze.cdx"
    else:
        result = analyser.change_code(records, "recoded", [1, 0], ["present", "absent"])
        expected = "recording_Aidant-recoded.cdx"
    assert [export.filename for export in result.files] == [expected, expected]

    def conflict(parent, filenames, existing, replace, rename):
        assert filenames == (expected,)
        assert not existing and replace is None
        return SimpleNamespace(result=rename("recording-rater-2"))

    monkeypatch.setattr(save_dialog, "_SaveConflictDialog", conflict)
    output_dir, _ = launch_export(result, operation, records, tmp_path, monkeypatch)
    for index, name in enumerate((expected, "recording-rater-2.cdx")):
        record = json.loads((output_dir / name).read_text(encoding="utf-8"))
        assert record["media"] == f"recording-{index}.mp4"


@pytest.mark.parametrize(
    "operation",
    [
        "statistics",
        "mutual_information",
        "complexity",
        "transition_probability",
        "influence_probability",
    ],
)
def test_table_exports_still_write_one_csv(operation, tmp_path, monkeypatch):
    records = sequence_records(2, "Aidant", "gaze", [0, 1, 0, 1])
    for record in records:
        record["filename"] = "P001/Visit; 1/Rater 1/" + record["filename"]
    parameters = {"lod": records}
    if operation in ("mutual_information", "influence_probability"):
        parameters = {
            "lod1": records,
            "lod2": sequence_records(2, "Patient", "movement", [0, 0, 1, 1]),
        }
    if operation in ("transition_probability", "influence_probability"):
        parameters["step"] = 1

    result = getattr(Symbolix(), operation)(**parameters)
    output_dir, _ = launch_export(
        result, operation, records, tmp_path, monkeypatch
    )

    exported_files = list(output_dir.iterdir())
    assert len(exported_files) == 1
    assert exported_files[0].suffix == ".csv"
    with exported_files[0].open(encoding="utf-8", newline="") as stream:
        headers, *rows = csv.reader(stream, delimiter=";")
    assert headers[0] == "Filename"
    assert len(rows) == 2
    for row, record in zip(rows, records):
        assert len(row) == len(headers)
        assert row[0].startswith(record["filename"])
