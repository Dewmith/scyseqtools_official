import csv
import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from scyseq.sequence import Alphabet, Sequence

from scyseqtools.analyser import resultpanel, save_dialog, synchronization
from scyseqtools.analyser.analyser import Application
from scyseqtools.analyser.methods import Method, write_codix_export
from scyseqtools.analyser.output_files import analysis_filename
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


@pytest.fixture
def export_footer():
    footer = resultpanel.ExportFooter.__new__(resultpanel.ExportFooter)
    footer.winfo_toplevel = Mock(return_value=None)
    footer._choose_destination = resultpanel._choose_output_folder
    footer.status = Mock()
    footer.export_button = Mock()
    footer.open_report = Mock()
    footer.open_folder = Mock()
    footer.set_result(None)
    return footer


def launch_export(result, name, records, tmp_path, monkeypatch, export_footer, *, existing=()):
    output_dir = tmp_path / "exports"
    output_dir.mkdir(exist_ok=True)
    for filename in existing:
        (output_dir / filename).write_text(f"original {filename}")
    monkeypatch.setattr(
        "tkinter.filedialog.askdirectory",
        lambda **kwargs: str(output_dir),
    )

    # Exercise the launch/save path without constructing the notebook widgets.
    method = Method.__new__(Method)
    method.name = name
    method.title = name.replace("_", " ").title()
    method.parent = SimpleNamespace(cwd=str(tmp_path))
    method.tab = None
    method.footer = export_footer
    method.parameters = []
    method.method = Mock(return_value=result)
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
    return output_dir, method


def test_finish_codix_batch_only_after_all_conflicts_are_resolved(
    tmp_path, monkeypatch, export_footer,
):
    records = sequence_records(3, "Aidant", "gaze", [0, 1, 0, 1])
    result = Symbolix().change_code(records, "recoded", [1, 0], ["present", "absent"])
    first, second, third = (export.filename for export in result.files)
    report_name = analysis_filename(("change_code", "report"), sorted((first, second, third)),
                                    extension=".html")
    choices = iter(["rename", "cancel", "rename", "replace", "rename report"])

    def conflict(parent, filenames, existing, replace, rename):
        choice = next(choices)
        if choice == "rename":
            assert filenames == (second,)
            with pytest.raises(ValueError, match="already in use"):
                rename(first)
            destinations = rename("alternative")
        elif choice == "rename report":
            assert filenames == (report_name,)
            destinations = rename("new report")
        else:
            assert filenames == (third,)
            destinations = replace if choice == "replace" else None
        return SimpleNamespace(result=destinations)

    monkeypatch.setattr(save_dialog, "_SaveConflictDialog", conflict)
    out, method = launch_export(result, "change_code", records, tmp_path, monkeypatch, export_footer,
                                existing=(second, third, report_name))
    assert {path.name: path.read_text() for path in out.iterdir()} == {
        name: f"original {name}" for name in (second, third, report_name)
    }
    assert method.footer.pending
    method.footer.open_report.state.assert_called_with(["disabled"])

    method.update_state({"files": [], "data": {}})
    assert method.footer.export()
    method.method.assert_called_once()
    assert (out / second).read_text() == f"original {second}"
    for index, filename in enumerate((first, "alternative.cdx", third)):
        assert json.loads((out / filename).read_text())["media"] == f"recording-{index}.mp4"
    report = out / "new report.html"
    assert "alternative.cdx" in report.read_text(encoding="utf-8")
    assert (out / report_name).read_text() == f"original {report_name}"
    assert method.footer.report_path == report
    assert method.footer.folder == out


def test_synchronization_reports_its_renamed_path(tmp_path, monkeypatch, export_footer):
    tool = synchronization.SynchronizationTool.__new__(synchronization.SynchronizationTool)
    tool.parent = SimpleNamespace(cwd=tmp_path)
    tool.selected_files, tool.gdata, tool.metadata = [], {}, {}
    tool.source_dir = None
    tool.source_site, tool.target_site = "first", "second"
    tool.source_code, tool.target_code = "activity", "support"
    tool._selected_value = lambda choice: choice
    tool.footer = export_footer
    original = tmp_path / synchronization.synchronization_filename(
        "first", "second", "activity", "support")
    original.write_text("original")
    choose = Mock(side_effect=["", str(tmp_path)])
    monkeypatch.setattr(resultpanel.filedialog, "askdirectory", choose)
    compute = Mock(return_value=(["Value"], [(42,)]))
    monkeypatch.setattr(synchronization, "build_synchronization_table", compute)
    monkeypatch.setattr(save_dialog, "_SaveConflictDialog", lambda *args: SimpleNamespace(result=args[-1]("new")))
    tool.launch()
    tool.footer.status.configure.assert_called_with(text="Not exported")
    tool.footer.export_button.configure.assert_called_with(text="Export")
    assert tool.footer.export()
    compute.assert_called_once()
    assert original.read_text() == "original"
    assert (tmp_path / "new.csv").read_text() == "Value\n42\n"
    assert tool.footer.report_path == tmp_path / "new.html"


@pytest.mark.parametrize("file_count", [1, 2, 3])
@pytest.mark.parametrize("operation", ["join", "change_code"])
def test_sequence_exports_write_every_file_with_source_metadata(
    operation, file_count, tmp_path, monkeypatch, export_footer,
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

    output_dir, method = launch_export(
        result, operation, records, tmp_path, monkeypatch, export_footer,
    )

    exported_files = sorted(output_dir.glob("*.cdx"))
    assert len(exported_files) == file_count
    for index, path in enumerate(exported_files):
        assert path.suffix == ".cdx"
        assert path.name.startswith(f"recording-{index}_")
        record = json.loads(path.read_text(encoding="utf-8"))
        source = method.metadata[records[index]["filename"]]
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
    report_path, = output_dir.glob(f"{operation}_report_*.html")
    report = report_path.read_text(encoding="utf-8")
    assert all(path.name in report for path in exported_files)


@pytest.mark.parametrize("operation", ["join", "change_code"])
def test_sequence_exports_from_duplicate_nested_names_have_distinct_defaults(
    operation, tmp_path, monkeypatch, export_footer,
):
    records = sequence_records(2, "Aidant", "gaze", [0, 1, 0, 1])
    for index, record in enumerate(records, start=1):
        record["filename"] = f"P001/S001/Rater {index}/recording.cdx"

    analyser = Symbolix()
    if operation == "join":
        result = analyser.join(records, records)
    else:
        result = analyser.change_code(records, "recoded", [1, 0], ["present", "absent"])
    names = [export.filename for export in result.files]
    assert len(set(names)) == 2

    conflict = Mock(side_effect=AssertionError("Distinct files should not conflict"))
    monkeypatch.setattr(save_dialog, "_SaveConflictDialog", conflict)
    output_dir, _ = launch_export(result, operation, records, tmp_path, monkeypatch, export_footer)
    for index, name in enumerate(names):
        record = json.loads((output_dir / name).read_text(encoding="utf-8"))
        assert record["media"] == f"recording-{index}.mp4"
    conflict.assert_not_called()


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
def test_table_exports_include_values_in_csv_and_html(operation, tmp_path, monkeypatch, export_footer):
    records = sequence_records(2, "Aidant", "gaze", [0, 1, 0, 1])
    records[0]["filename"] = "P001/Visit; 1 & 2/Rater 1/" + records[0]["filename"]
    records[1]["filename"] = "P002/Visit\u20282/Rater 1/" + records[1]["filename"]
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
        result, operation, records, tmp_path, monkeypatch, export_footer,
    )

    csv_path = output_dir / result.filename
    html_path = csv_path.with_suffix(".html")
    assert set(output_dir.iterdir()) == {csv_path, html_path}
    with csv_path.open(encoding="utf-8", newline="") as stream:
        headers, *rows = csv.reader(stream, delimiter=";")
    assert headers[0] == "Filename"
    assert len(rows) == 2
    for row, record in zip(rows, records):
        assert len(row) == len(headers)
        assert row[0].startswith(record["filename"])
    assert "Visit; 1 &amp; 2" in html_path.read_text(encoding="utf-8")


def test_symbolix_default_names_include_the_recording_batch_and_analysis_settings():
    source = sequence_records(2, "Aidant", "gaze", [0, 1, 0, 1])
    target = sequence_records(2, "Patient", "movement", [1, 1, 0, 0])
    analyser = Symbolix()
    assert analyser.complexity(source).filename != analyser.complexity(source[:1]).filename
    transition = analyser.transition_probability(source, 1).filename
    assert "_lag_1_samples_" in transition
    assert transition != analyser.transition_probability(source[:1], 1).filename
    assert transition != analyser.transition_probability(source, 2).filename
    information = analyser.mutual_information(source, target).filename
    assert information != analyser.mutual_information(source[:1], target[:1]).filename
    assert information != analyser.mutual_information(target, source).filename
    assert analyser.join(source, target).files[0].filename != analyser.join(target, source).files[0].filename


def test_change_code_defaults_include_source_track_and_recoding_rules(tmp_path, monkeypatch, export_footer):
    source = sequence_records(1, "Aidant", "gaze", [0, 1, 0, 1])
    different_code = [dict(source[0], codename="movement")]
    analyser = Symbolix()
    variants = [
        analyser.change_code(source, "recoded", [1, 0], ["present", "absent"]),
        analyser.change_code(source, "recoded", [0, 1], ["present", "absent"]),
        analyser.change_code(source, "recoded", [1, 0], ["other", "absent"]),
        analyser.change_code(different_code, "recoded", [1, 0], ["present", "absent"]),
    ]
    assert len({result.files[0].filename for result in variants}) == 4
    for result in variants[:2]:
        output_dir, _ = launch_export(result, "change_code", source, tmp_path, monkeypatch, export_footer)
    assert len(list(output_dir.glob("change_code_report_*.html"))) == 2


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
                    reason="Tk window tests require a display")
def test_join_tab_exports_and_opens_codix_report(tmp_path, monkeypatch, capsys, check_open_export):
    data = tmp_path / "data"
    data.mkdir()
    labels = Alphabet(["Absent", "Present"])
    write_codix_export(data / "recording.cdx", {
        "Room": {"Gaze": Sequence([1, 0, 0, 1], labels)},
        "Hall": {"Gaze": Sequence([1, 0, 1, 0], labels)},
    })
    choose = Mock(return_value=str(tmp_path))
    errors = Mock()
    monkeypatch.setattr(resultpanel.filedialog, "askdirectory", choose)
    monkeypatch.setattr(resultpanel.messagebox, "showerror", errors)
    with capsys.disabled():
        app = Application()
    try:
        app.get_directory()
        app.available.variables["recording.cdx"].set(True)
        app.load_file()
        app.geometry("640x420")
        app.notebook.selectpage("Join")
        app.update()
        method = next(item for item in app.methods if getattr(item, "name", "") == "join")
        assert method.footer.winfo_ismapped()
        assert method.footer.export_button.instate(["disabled"])
        for index, param in enumerate(method.parameters):
            param.value.sget.selection_set(index)
            select = next(widget for widget in param.tk.winfo_children()
                          if widget.winfo_class() == "TButton" and widget.cget("text") == "Select")
            select.invoke()
            param.value.cget.selection_set(0)
        launch = next(widget for widget in method.tab.winfo_children()
                      if widget.winfo_class() == "TButton" and widget.cget("text") == "Launch")
        launch.invoke()
        errors.assert_not_called()
        report, = tmp_path.glob("join_report_*.html")
        check_open_export(method.footer, report)
        assert len(list(tmp_path.glob("*.cdx"))) == 1
    finally:
        app.destroy()
