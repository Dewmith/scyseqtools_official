import json
import os
import sys
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scyseqtools.encoder import newcode
from scyseqtools.encoder.codebookdraft import Behavior
from scyseqtools.encoder.project import Selection


pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="Tk window tests require a display",
)


@pytest.fixture
def dialogs(monkeypatch):
    dialogs = SimpleNamespace(error=Mock(), info=Mock(), confirm=Mock(return_value=False))
    monkeypatch.setattr(newcode.messagebox, "showerror", dialogs.error)
    monkeypatch.setattr(newcode.messagebox, "showinfo", dialogs.info)
    monkeypatch.setattr(newcode.messagebox, "askokcancel", dialogs.confirm)
    return dialogs


def open_editor(app, *, continuous=False):
    app.home.buttons[0].invoke()
    form = app.newcode
    if continuous:
        form.modes.select(form.continuous)
    app.update()
    return form


def record_fixed_code(editor, code, items):
    editor.tmpcode.set(code)
    editor.tmpitems.set(items)
    editor.code_button.invoke()


def record_fixed_site(editor, name, *indices):
    editor.tmpsite.set(name)
    for index in indices:
        editor.codelist.selection_set(index)
    editor.site_button.invoke()


def add_behavior(editor, name, kind=None):
    editor.add_item_button.invoke()
    row = editor.behavior_rows[-1]
    row.name.insert(0, name)
    if kind is not None:
        row.kind.current(kind)
        row.kind.event_generate("<<ComboboxSelected>>")
    return row


def record_code(editor, name, *behaviors):
    editor.code_name.set(name)
    for item, kind in behaviors:
        add_behavior(editor, item, kind)
    editor.record_code_button.invoke()


def check_code(editor, name):
    checkbox = next(child for child in editor.code_picker.content.winfo_children() if child.cget("text") == name)
    checkbox.invoke()


def select_summary(app, table, name):
    table.tree.selection_set(name)
    app.update()


def test_switching_tabs_preserves_project_and_both_drafts(launch, managed_project, dialogs):
    app = launch()
    app.project = managed_project
    form = open_editor(app)
    fixed, continuous = form.discontinuous, form.continuous
    assert form.modes.select() == str(fixed)
    assert [form.modes.tab(tab, "text") for tab in form.modes.tabs()] == [
        "Discontinuous coding", "Continuous coding",
    ]
    assert not continuous.draft.codes and not continuous.behavior_rows
    session = form.project_session.boxes
    session["Participant"].set("Participant 1")
    session["Participant"].event_generate("<<ComboboxSelected>>")
    session["Session"].set("Session 2")
    session["Session"].event_generate("<<ComboboxSelected>>")
    assert form.project_session.get() == Selection("P001", "S002")
    form.project_name.set("Observation")
    form.description_text.insert("1.0", "Same project across tabs")
    fixed.period.set("2.5")
    record_fixed_code(fixed, "Movement", "still, moving")
    record_fixed_site(fixed, "Participant", 0)
    fixed.tmpcode.set("Posture")
    fixed.tmpitems.set("sitting, ")
    fixed.tmpsite.set("Observer")
    fixed.codelist.selection_set(0)

    form.modes.select(continuous)
    app.update()
    record_code(continuous, "Movement", ("Still", 0), ("Jump", 1))
    continuous.subject_name.set("Child")
    check_code(continuous, "Movement")
    continuous.add_subject_button.invoke()
    continuous.code_name.set("Posture")
    unfinished_row = add_behavior(continuous, "Sitting", 0)
    continuous.subject_name.set("Mother")
    check_code(continuous, "Movement")
    app.update()

    form.modes.select(fixed)
    app.update()
    assert fixed.period.get() == "2.5"
    assert (fixed.tmpcode.get(), fixed.tmpitems.get(), fixed.tmpsite.get()) == ("Posture", "sitting, ", "Observer")
    assert fixed.codelist.curselection() == (0,)
    assert fixed.codes == {"Movement": ["still", "moving"]}
    assert fixed.sites == {"Participant": ["Movement"]}

    form.modes.select(continuous)
    app.update()
    assert form.project_name.get() == "Observation"
    assert form.description_text.get("1.0", "end-1c") == "Same project across tabs"
    assert form.project_session.get() == Selection("P001", "S002")
    assert continuous.draft.codes["Movement"] == (Behavior("Still", "state"), Behavior("Jump", "event"))
    assert dict(continuous.draft.subjects) == {"Child": ("Movement",)}
    assert continuous.code_name.get() == "Posture"
    assert continuous.behavior_rows == [unfinished_row]
    assert (unfinished_row.name.get(), unfinished_row.kind.get()) == ("Sitting", "State")
    assert continuous.subject_name.get() == "Mother"
    assert continuous.selected_codes() == ("Movement",)
    dialogs.error.assert_not_called()
    dialogs.info.assert_not_called()


@pytest.mark.parametrize("with_continuous_input", [True, False], ids=["continuous", "discontinuous"])
def test_back_checks_unsaved_input_in_the_inactive_tab(launch, dialogs, with_continuous_input):
    app = launch()
    form = open_editor(app, continuous=with_continuous_input)
    if with_continuous_input:
        add_behavior(form.continuous, "")
        active = form.discontinuous
    else:
        form.discontinuous.period.set("2")
        active = form.continuous
    form.modes.select(active)
    app.update()
    dialogs.confirm.side_effect = [False, True]

    app._back_button.invoke()
    assert form.winfo_exists() and form.has_input()
    assert form.modes.select() == str(active)
    if with_continuous_input:
        assert len(form.continuous.behavior_rows) == 1
    else:
        assert form.discontinuous.period.get() == "2"
    app._back_button.invoke()
    app.update()
    assert dialogs.confirm.call_count == 2
    assert not form.winfo_exists()
    assert app.home.winfo_viewable()


def test_behavior_validation_and_removing_a_row_preserve_the_editor(launch, dialogs):
    app = launch()
    editor = open_editor(app, continuous=True).continuous
    editor.code_name.set(" Movement ")
    first = add_behavior(editor, " Still ")
    blank = add_behavior(editor, "", 1)
    last = add_behavior(editor, "Jump", 1)
    app.update()
    assert app.focus_get() == last.name
    assert first.kind.get() == ""
    assert tuple(first.kind["values"]) == ("State", "Point event")
    assert first.kind.instate(["readonly"])

    editor.record_code_button.invoke()
    assert "Select State or Point event" in dialogs.error.call_args.args[1]
    assert editor.code_name.get() == " Movement "
    assert editor.behavior_rows == [first, blank, last]
    assert last.kind.get() == "Point event"
    first.kind.current(0)
    editor.record_code_button.invoke()
    assert "name for item 2" in dialogs.error.call_args.args[1]
    blank.name.insert(0, "Still")
    editor.record_code_button.invoke()
    assert "already used" in dialogs.error.call_args.args[1]
    assert not editor.draft.codes
    blank.remove.invoke()
    assert editor.behavior_rows == [first, last]

    editor.record_code_button.invoke()
    assert editor.draft.codes["Movement"] == (Behavior("Still", "state"), Behavior("Jump", "event"))
    assert editor.code_table.tree.item("Movement", "values")[1] == "Still (State), Jump (Point event)"
    assert set(editor.subject_choices) == {"Movement"}
    assert editor.code_name.get() == "" and not editor.behavior_rows
    record_code(editor, "Movement ", ("Running", 0))
    assert "already exists" in dialogs.error.call_args.args[1]
    assert editor.behavior_rows[0].name.get() == "Running"
    assert len(editor.draft.codes["Movement"]) == 2


def test_editing_and_deleting_codes_and_subjects_updates_links(launch, dialogs):
    app = launch()
    editor = open_editor(app, continuous=True).continuous
    record_code(editor, "Movement", ("Still", 0), ("Jump", 1))
    record_code(editor, "Posture [base]", ("Sitting", 0))
    editor.subject_name.set("Child")
    editor.add_subject_button.invoke()
    assert "Select at least one code" in dialogs.error.call_args.args[1]
    assert editor.subject_name.get() == "Child"
    check_code(editor, "Movement")
    check_code(editor, "Posture [base]")
    editor.add_subject_button.invoke()
    editor.subject_name.set("Mother")
    check_code(editor, "Movement")
    editor.add_subject_button.invoke()
    assert editor.draft.subjects["Child"] == ("Movement", "Posture [base]")
    assert editor.draft.subjects["Mother"] == ("Movement",)

    select_summary(app, editor.code_table, "Movement")
    editor.code_table.buttons[2].invoke()
    assert "assigned to 'Child'" in dialogs.error.call_args.args[1]
    dialogs.confirm.assert_not_called()
    editor.subject_name.set("Teacher")
    check_code(editor, "Movement")
    editor.code_table.buttons[1].invoke()
    assert editor.code_name.get() == "Movement"
    assert [(row.name.get(), row.kind.get()) for row in editor.behavior_rows] == [
        ("Still", "State"), ("Jump", "Point event"),
    ]
    editor.code_name.set("Activity")
    editor.record_code_button.invoke()
    assert editor.selected_codes() == ("Activity",)
    assert editor.subject_name.get() == "Teacher"
    assert editor.draft.subjects["Child"] == ("Activity", "Posture [base]")
    assert editor.draft.subjects["Mother"] == ("Activity",)
    assert "Movement" not in editor.subject_choices

    select_summary(app, editor.subject_table, "Child")
    editor.subject_table.buttons[1].invoke()
    dialogs.confirm.assert_called_once()
    assert editor.subject_name.get() == "Teacher"
    assert editor.selected_codes() == ("Activity",)
    editor.clear_subject_button.invoke()
    editor.subject_table.buttons[1].invoke()
    assert editor.subject_name.get() == "Child"
    assert set(editor.selected_codes()) == {"Activity", "Posture [base]"}
    editor.subject_name.set("Participant 1")
    check_code(editor, "Activity")
    editor.add_subject_button.invoke()
    assert editor.draft.subjects["Participant 1"] == ("Posture [base]",)

    dialogs.confirm.return_value = True
    select_summary(app, editor.subject_table, "Mother")
    editor.subject_table.buttons[2].invoke()
    assert "Mother" not in editor.draft.subjects
    assert "Activity" in editor.draft.codes
    select_summary(app, editor.code_table, "Activity")
    editor.code_table.buttons[2].invoke()
    assert set(editor.draft.codes) == {"Posture [base]"}
    assert set(editor.subject_choices) == {"Posture [base]"}
    assert editor.subject_table.tree.item("Participant 1", "values")[1] == "Posture [base]"


def test_continuous_save_validates_without_opening_a_file_dialog(launch, dialogs, tmp_path, monkeypatch):
    app = launch()
    form = open_editor(app, continuous=True)
    editor = form.continuous
    form.project_name.set(" Study ")
    form.description_text.insert("1.0", " Observations ")
    record_code(editor, " Movement ", (" Still ", 0), (" Jump ", 1))
    editor.subject_name.set(" Child ")
    check_code(editor, "Movement")
    editor.add_subject_button.invoke()
    choose_file = Mock()
    monkeypatch.setattr(newcode.filedialog, "asksaveasfilename", choose_file)
    before = set(tmp_path.iterdir())
    row = add_behavior(editor, "")
    form.save_button.invoke()
    assert "Record or clear" in dialogs.error.call_args.args[1]
    assert editor.behavior_rows == [row]
    editor.clear_code_button.invoke()
    editor.subject_name.set("Teacher")
    form.save_button.invoke()
    assert dialogs.error.call_count == 2
    assert editor.subject_name.get() == "Teacher"
    editor.clear_subject_button.invoke()

    form.save_button.invoke()
    assert "File saving is unavailable" in dialogs.info.call_args.args[1]
    assert editor.winfo_exists() and form.has_input()
    assert form.prepare_continuous_draft()["item_types"] == {
        "Movement": {"Still": "state", "Jump": "event"},
    }
    choose_file.assert_not_called()
    assert set(tmp_path.iterdir()) == before


def test_fixed_interval_save_keeps_an_unsaved_continuous_draft(launch, dialogs, tmp_path, monkeypatch):
    app = launch()
    form = open_editor(app)
    fixed, continuous = form.discontinuous, form.continuous
    form.project_name.set("Study")
    form.description_text.insert("1.0", "Observations")
    fixed.period.set("2.5")
    record_fixed_code(fixed, "Camera gaze", "still, moving")
    record_fixed_site(fixed, "Participant", 0)
    form.modes.select(continuous)
    app.update()
    row = add_behavior(continuous, "Jump", 1)
    form.modes.select(fixed)
    app.update()
    output = tmp_path / "study.jod"
    save_file = Mock(side_effect=["", str(output)])
    monkeypatch.setattr(newcode.filedialog, "asksaveasfilename", save_file)

    form.save_button.invoke()
    assert not output.exists()
    assert fixed.period.get() == "2.5" and continuous.behavior_rows == [row]
    form.save_button.invoke()
    specs = json.loads(output.read_text(encoding="utf-8"))
    assert specs["codes"] == {"Camera gaze": ["still", "moving"]}
    assert specs["sites"] == {"Participant": ["Camera gaze"]}
    assert specs["period"] == 2.5
    assert continuous.behavior_rows == [row]
    assert form.modes.select() == str(fixed)
    assert form.has_input()
    continuous.clear_code()
    assert not form.has_input()
    fixed.period.set("3")
    assert form.has_input()
    dialogs.error.assert_not_called()


@pytest.mark.parametrize("dpi", [96, 144], ids=["100-percent", "150-percent"])
def test_resize_scroll_and_keyboard_navigation(launch, dialogs, dpi):
    app = launch()
    app.tk.call("tk", "scaling", dpi / 72)
    form = open_editor(app, continuous=True)
    editor = form.continuous
    app.geometry(f"{1100 * dpi // 96}x950")
    editor.code_name.set("Movement")
    long_name = "Watching the other participant " * 9 + "(throughout the activity)"
    for index in range(12):
        add_behavior(editor, f"Behavior {index}", index % 2)
    last = add_behavior(editor, long_name, 1)
    app.update()
    form.description_text.focus_force()
    app.update()
    following = form.description_text.tk_focusNext()
    form.description_text.event_generate("<Tab>")
    app.update()
    assert app.focus_get() == following
    assert form.description_text.get("1.0", "end-1c") == ""
    form.description_text.focus_force()
    form.description_text.event_generate("<Shift-Tab>")
    app.update()
    assert app.focus_get() == form.name_entry
    last.name.focus_force()
    app.update()
    assert editor.code_table.grid_info()["row"] == editor.subject_table.grid_info()["row"]
    assert editor.code_table.grid_info()["column"] != editor.subject_table.grid_info()["column"]
    assert editor.behavior_viewport.view()[0] > 0
    assert editor.code_entry.tk_focusNext() == editor.behavior_rows[0].name
    assert last.name.tk_focusNext() == last.kind
    assert last.kind.tk_focusNext() == last.remove

    app.geometry("640x450")
    app.update()
    assert editor.code_table.grid_info()["row"] < editor.subject_table.grid_info()["row"]
    assert editor.view()[1] - editor.view()[0] < 1
    form.save_button.focus_force()
    app.update()
    assert form.save_button.winfo_rooty() + form.save_button.winfo_height() <= app.winfo_rooty() + app.winfo_height()
    last.name.focus_force()
    app.update()
    assert last.name.winfo_rooty() >= editor.canvas.winfo_rooty()
    assert last.name.winfo_rooty() + last.name.winfo_height() <= (
        editor.canvas.winfo_rooty() + editor.canvas.winfo_height()
    )
    editor.record_code_button.invoke()
    for index in range(8):
        record_code(editor, f"Observation code with a long title {index}", ("Present", 0))
    select_summary(app, editor.code_table, "Movement")
    editor.code_table.tree.yview_moveto(0)
    assert editor.code_table.tree.yview()[1] < 1
    assert editor.code_picker.view()[1] < 1
    editor.code_table.buttons[0].invoke()
    details, = (child for child in editor.winfo_children() if isinstance(child, tk.Toplevel))
    detail_text, = (child for child in details.winfo_children() if isinstance(child, tk.Text))
    assert detail_text["state"] == "disabled"
    assert f"{long_name} (Point event)" in detail_text.get("1.0", "end-1c")
    details.destroy()
    dialogs.error.assert_not_called()
