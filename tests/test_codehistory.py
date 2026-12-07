import json
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from scyseqtools.encoder import encoder, playercontrol
from scyseqtools.encoder.codehistory import filter_choices, observations, site_colors


tk_window = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="Tk window tests require a display",
)


@pytest.fixture
def scheme():
    return {"period": 3, "sites": {"parent": ["movement", "sound"], "child": ["sound"]},
            "codes": {"sound": ["quiet", "loud"], "movement": ["still", "quiet"]}}


def test_dynamic_filters_and_colors(scheme):
    encoding = {site: {c: scheme["codes"][c] for c in codes}
                for site, codes in scheme["sites"].items()}
    encoding["visitor"] = {"gaze": ["quiet", "away"]}
    data = {"child": {"sound": [0]}, "parent": {"sound": [1], "movement": [1]},
            "visitor": {"gaze": [0]}}
    choices = filter_choices(encoding)
    assert list(choices).count("Value: quiet") == 1
    assert list(observations(encoding, data, 1, choices["Site: parent"])) == [
        ("parent", "movement: quiet, sound: loud")]
    assert list(observations(encoding, data, 1, choices["Category: sound"])) == [
        ("child", "sound: quiet"), ("parent", "sound: loud")]
    assert list(observations(encoding, data, 1, choices["Value: quiet"])) == [
        ("child", "sound: quiet"), ("parent", "movement: quiet"), ("visitor", "gaze: quiet")]
    assert len(list(observations(encoding, data, 1, choices["All"]))) == 3
    assert not list(observations(encoding, data, 1, choices["Value: away"]))
    colors = site_colors(encoding)
    assert len(set(colors.values())) == 3
    assert colors == site_colors(dict(reversed(list(encoding.items()))))


@pytest.fixture
def session_files(tmp_path, monkeypatch, scheme):
    player = Mock()
    player.get_length.return_value = 60_000
    player.get_time.return_value = 0
    monkeypatch.setattr(playercontrol, "create_player_backend", Mock(return_value=player))
    monkeypatch.setattr(encoder.U, "media_track_types", lambda path: {"Audio"})
    media = tmp_path / "media.wav"
    media.touch()
    code = tmp_path / "framework.jod"
    scheme["filename"] = str(code)
    code.write_text(json.dumps(scheme))
    return media, code, tmp_path / "session.cdx", player


def apply_filter(history, choice):
    history.filter.set(choice)
    history.filter.event_generate("<<ComboboxSelected>>")
    return history.body.get("1.0", "end-1c")


def choose_media_action(monkeypatch, label):
    from scyseqtools.encoder import infoframe

    class ChooseMediaPlacement(infoframe.MediaPlacementDialog):
        def grab_set(self):
            super().grab_set()
            button_frame = self.winfo_children()[-1]
            button = next(child for child in button_frame.winfo_children() if child.cget("text") == label)
            self.after(0, button.invoke)

    monkeypatch.setattr(infoframe, "MediaPlacementDialog", ChooseMediaPlacement)


@pytest.mark.parametrize("copy_to_session", [True, False], ids=["project-copy", "standalone"])
def test_media_choice_controls_saved_path_and_retrieval(
        launch, session_files, managed_project, tmp_path, monkeypatch, copy_to_session):
    from scyseqtools.encoder.project import Selection

    media, code, standalone_cdx, _ = session_files
    media.write_bytes(b"recording")
    selection = Selection("P001", "S001", "R001")
    folder = managed_project.directory("media", selection)
    app = launch()
    app.project = managed_project
    app.start_session()
    app.info.selectors.set(selection)
    choose_media_action(monkeypatch, "Copy to session" if copy_to_session else "Use standalone")
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", Mock(side_effect=[str(media), str(code)]))

    app.info.media_load.invoke()
    if copy_to_session:
        recording = folder / media.name
        assert recording.read_bytes() == media.read_bytes() == b"recording"
        assert app.info.selectors.get() == selection
        for label in ("Participant", "Session"):
            assert app.info.selectors.boxes[label].instate(["disabled"])
        assert app.info.selectors.boxes["Rater"].instate(["readonly", "!disabled"])
        cdx = managed_project.directory("data", selection) / "P001_S001_R001_seq-001.cdx"
    else:
        assert not folder.exists()
        assert app.info.selectors.get() == Selection()
        recording = media
        cdx = standalone_cdx

    assert app.container["media"] == recording.as_posix()
    assert app.info.directory_msg.cget("text") == str(recording.parent)
    app.info.code_load.invoke()
    app.framework.spec_frame.person.set("Alice")
    app.framework.spec_frame.start_but.invoke()
    app.control.step_play(0, 3123)
    app.update()
    enter_sample(app.framework, "quiet", "first observation")
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", lambda **_: str(cdx))
    app.framework.coding_frame.record_but.invoke()

    saved = json.loads(cdx.read_bytes())
    assert saved["media"] == recording.as_posix()
    if copy_to_session:
        assert saved["project_context"] == managed_project.sequence_identity(selection, 1)
        media.rename(tmp_path / "moved.wav")
    else:
        assert "project_context" not in saved
        assert not folder.exists()
    app._return_home()
    app.retrieve_session()
    choose = Mock(return_value=str(cdx))
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose)
    app.info.data_load.invoke()
    choose.assert_called_once()
    assert app.info.session_path == cdx
    assert app.container["media"] == recording.as_posix()


def test_copied_recording_can_be_retried_after_player_failure(
        launch, session_files, managed_project, monkeypatch):
    from scyseqtools.encoder.project import Selection

    media, _, _, player = session_files
    media.write_bytes(b"recording")
    selection = Selection("P001", "S001")
    recording = managed_project.directory("media", selection) / media.name
    app = launch()
    app.project = managed_project
    app.start_session()
    app.info.selectors.set(selection)
    choose_media_action(monkeypatch, "Copy to session")
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", Mock(return_value=str(media)))
    backend = Mock(side_effect=[RuntimeError("Player unavailable"), player])
    monkeypatch.setattr(playercontrol, "create_player_backend", backend)
    error = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "showerror", error)

    app.info.media_load.invoke()
    assert recording.read_bytes() == media.read_bytes()
    assert recording.as_posix() in error.call_args.args[1]
    assert not app.container["media"]
    assert app.info.media_load.instate(["!disabled"])
    assert app.info.selectors.boxes["Session"].instate(["!disabled"])

    app.info.media_load.invoke()
    assert app.container["media"] == recording.as_posix()
    assert list(recording.parent.iterdir()) == [recording]
    assert app.info.selectors.boxes["Session"].instate(["disabled"])
    error.assert_called_once()


@pytest.mark.parametrize("action", ["Use file’s session", "Cancel"])
def test_media_from_another_session_can_open_in_place_or_cancel(
        launch, session_files, managed_project, monkeypatch, action):
    from scyseqtools.encoder.project import Selection

    media, _, _, _ = session_files
    selected = Selection("P001", "S001", "R001")
    mapped = Selection("P001", "S002", "R001")
    folder = managed_project.directory("media", mapped)
    folder.mkdir(parents=True)
    media = media.rename(folder / media.name)
    app = launch()
    app.project = managed_project
    app.start_session()
    app.info.selectors.set(selected)
    choose_media_action(monkeypatch, action)
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", lambda **_: str(media))

    app.info.media_load.invoke()
    assert not managed_project.directory("media", selected).exists()
    if action == "Cancel":
        assert not app.container["media"]
        assert app.info.media_load.instate(["!disabled"])
        assert app.info.selectors.get() == selected
    else:
        assert app.container["media"] == media.as_posix()
        assert app.info.selectors.get() == mapped


def test_project_coding_copy_and_resume(launch, session_files, managed_project, tmp_path, monkeypatch):
    from pathlib import Path

    from scyseqtools.encoder.project import Selection

    media, code, _, _ = session_files
    selection = Selection("P001", "S001", "R001")
    media_folder = managed_project.directory("media", selection)
    code_folder = managed_project.directory("codebooks", selection)
    media_folder.mkdir(parents=True)
    code_folder.mkdir(parents=True)
    media = media.rename(media_folder / media.name)
    code = code.rename(code_folder / code.name)
    monkeypatch.setattr(encoder.filedialog, "askdirectory", lambda **_: str(managed_project.root))
    confirm = Mock(return_value=True)
    monkeypatch.setattr(encoder.tkinter.messagebox, "askyesno", confirm)

    def unexpected_dialog(title, message, **kwargs):
        pytest.fail(f"Unexpected dialog {title!r}: {message}")

    for name in ("showerror", "showinfo", "showwarning"):
        monkeypatch.setattr(encoder.tkinter.messagebox, name, unexpected_dialog)
    app = launch()
    app.open_project()
    monkeypatch.setattr(encoder, "ProjectDetails", lambda *args, **kw: pytest.fail("Unexpected project form"))
    app.start_session()
    choose = Mock(side_effect=[str(media), str(code)])
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose)
    app.info.ask_media()
    assert choose.call_args.kwargs["initialdir"] == managed_project.root / "media"
    assert app.info.selectors.get() == selection.session_only()
    app.info.ask_code()
    assert choose.call_args.kwargs["initialdir"] == code_folder
    assert choose.call_args.kwargs["filetypes"] == [("Code definition", "*.jod")]
    app.info.selectors.boxes["Rater"].set(app.info.selectors.rater_options()["R001"])
    app.info.prefill_rater()
    framework = app.framework
    assert framework.spec_frame.person.get() == ""
    framework.spec_frame.person.set("Alice")
    framework.spec_frame.start_but.invoke()
    confirm.assert_not_called()
    assert app.info.selectors.boxes["Rater"].instate(["disabled"])

    def proposed_path(**kwargs):
        return str(Path(kwargs["initialdir"]) / kwargs["initialfile"])

    first_save = Mock(side_effect=proposed_path)
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", first_save)
    app.control.step_play(0, 3123)
    app.update()
    enter_sample(framework, "quiet", "first")
    framework.coding_frame.record_but.invoke()
    folder = managed_project.directory("data", selection)
    original = folder / "P001_S001_R001_seq-001.cdx"
    assert first_save.call_args.kwargs["initialdir"] == folder
    assert app.info.session_path == original
    first = json.loads(original.read_bytes())
    assert first["project_context"] == managed_project.sequence_identity(selection, 1)
    assert first["history"][0][1] == "Alice"
    assert json.loads((folder.parent / "rater-map.json").read_bytes())["raters"] == {
        "R001": {"folder": "Rater 1", "name": "Alice"},
    }

    external = tmp_path / "share"
    external.mkdir()
    (external / "renamed.cdx").write_text(json.dumps(dict(
        first, project_context=managed_project.sequence_identity(selection, 3))))
    choose_save = Mock(side_effect=["", str(external / "typed.cdx")])
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", choose_save)
    assert not app.info.save_as()
    assert app.info.session_path == original
    framework.coding_frame.comment.set("pending")
    assert app.info.save_as()
    copy = external / "P001_S001_R001_seq-004.cdx"
    assert app.info.session_path == copy
    assert json.loads(copy.read_bytes())["comments"] == ["first"]
    assert framework.coding_frame.comment.get() == "pending"

    framework.coding_frame.comment.set("first")
    app.control.step_play(0, 6123)
    app.update()
    enter_sample(framework, "loud", "second")
    framework.coding_frame.record_but.invoke()
    assert json.loads(original.read_bytes()) == first
    assert json.loads(copy.read_bytes())["comments"] == ["first", "second"]
    assert choose_save.call_count == 2

    renamed = copy.rename(folder / "renamed.cdx")
    failure = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "showerror", failure)
    assert not app.info.save_data(app.container, app)
    assert not copy.exists()
    assert "Reopen it or use Save As" in failure.call_args.args[1]

    app._return_home()
    app.retrieve_session()
    choose = Mock(return_value=str(renamed))
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose)
    app.info.ask_data()
    assert choose.call_args.kwargs["initialdir"] == folder
    assert app.info.save_data(app.container, app)
    assert app.info.session_path == renamed
    assert json.loads(renamed.read_bytes())["project_context"]["sequence_number"] == 4

    other_rater = folder.with_name("Rater 2")
    other_rater.mkdir()
    conflict = renamed.rename(other_rater / renamed.name)
    app._return_home()
    app.retrieve_session()
    assert app.info.read_data(conflict)
    assert confirm.call_args.args[0] == "Project identity conflict"
    assert app.info.session_path == conflict
    assert app.container["project_context"]["rater_id"] == "R001"


def test_first_record_reserves_typed_rater_and_redo_reuses_folder(
        launch, session_files, managed_project, monkeypatch):
    from pathlib import Path

    from scyseqtools.encoder import infoframe
    from scyseqtools.encoder.project import Selection

    media, code, _, _ = session_files
    selection = Selection("P001", "S001")
    project = managed_project.save(dict(managed_project.spec, raters={}))
    folder = project.directory("media", selection)
    folder.mkdir(parents=True)
    media = media.rename(folder / media.name)
    monkeypatch.setattr(encoder.filedialog, "askdirectory", lambda **_: str(project.root))
    failure = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "showerror", failure)
    app = launch()
    app.open_project()

    def start(rater_id=""):
        app.start_session()
        pick = Mock(side_effect=[str(media), str(code)])
        monkeypatch.setattr(encoder.filedialog, "askopenfilename", pick)
        app.info.ask_media()
        app.info.ask_code()
        form = app.framework.spec_frame
        assert form.person.get() == ""
        assert app.info.selectors.get().rater == ""
        assert any(widget.cget("text").strip() == "Rater:" for widget in form.winfo_children()
                   if widget.winfo_class() == "Label")
        if rater_id:
            box = app.info.selectors.boxes["Rater"]
            box.set(app.info.selectors.rater_options()[rater_id])
            app.info.prefill_rater()
            assert box.get() == "Alice (R001 · Rater 1)"
            assert form.person.get() == "Alice"
            assert form.person_ent.cget("state") == "readonly"
            box.set("")
            app.info.prefill_rater()
            assert form.person.get() == ""
            assert form.person_ent.cget("state") == "normal"
            box.set(app.info.selectors.rater_options()[rater_id])
            app.info.prefill_rater()
        else:
            form.person.set(" Alice ")
        form.start_but.invoke()
        app.control.step_play(0, 3123)
        app.update()
        enter_sample(app.framework, "quiet", "pending observation")

    start()
    assert not (project.root / "data").exists()
    choose = Mock(return_value="")
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", choose)
    with monkeypatch.context() as patch:
        patch.setattr(infoframe, "prepare_rater_folder", Mock(side_effect=OSError("Map unavailable")))
        app.framework.coding_frame.record_but.invoke()
    choose.assert_not_called()
    assert "Map unavailable" in failure.call_args.args[1]
    assert app.framework.coding_frame.comment.get() == "pending observation"
    assert app.info.session_path is None
    assert not app.recorded_steps

    def pick_default(**options):
        return str(Path(options["initialdir"]) / options["initialfile"])

    app.framework.coding_frame.record_but.invoke()
    assert app.info.session_path is None
    assert app.framework.coding_frame.comment.get() == "pending observation"
    choose.side_effect = pick_default
    app.framework.coding_frame.record_but.invoke()
    original = app.info.session_path
    assert original.name == "P001_S001_R001_seq-001.cdx"
    assert original.parent == project.root / "data" / "Participant 1" / "Session 1" / "Rater 1"
    assert json.loads((original.parent.parent / "rater-map.json").read_bytes())["raters"] == {
        "R001": {"folder": "Rater 1", "name": "Alice"},
    }
    saved = original.read_bytes()

    app._return_home()
    start("R001")
    app.framework.coding_frame.record_but.invoke()
    assert app.info.session_path == original.with_name("P001_S001_R001_seq-002.cdx")
    assert original.read_bytes() == saved


def test_project_save_retries_a_number_taken_after_the_picker(launch, managed_project, monkeypatch):
    from pathlib import Path

    from scyseqtools.encoder import infoframe
    from scyseqtools.encoder.project import Selection

    selection = Selection("P001", "S001", "R001")
    app = launch()
    app.project = managed_project
    app.start_session()
    app.info._coding_selection = selection
    notices = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "showinfo", notices)
    picker = Mock(side_effect=lambda **options: str(Path(options["initialdir"]) / options["initialfile"]))
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", picker)
    publish = infoframe.write_text

    def race_once(path, text, *, replace):
        if path.name.endswith("seq-001.cdx"):
            path.write_text("Another Encoder saved this.")
        publish(path, text, replace=replace)

    monkeypatch.setattr(infoframe, "write_text", race_once)
    assert app.info.save_data(app.container, app)
    assert app.info.session_path.name == "P001_S001_R001_seq-002.cdx"
    first = app.info.session_path.with_name("P001_S001_R001_seq-001.cdx")
    assert first.read_text() == "Another Encoder saved this."
    assert [call.kwargs["initialfile"] for call in picker.call_args_list] == [
        "P001_S001_R001_seq-001.cdx", "P001_S001_R001_seq-002.cdx",
    ]
    assert notices.call_args.args[0] == "Sequence already exists"


def click_text(body, index):
    x, y, width, height = body.bbox(index)
    body.event_generate("<Button-1>", x=x + width // 2, y=y + height // 2)


def enter_sample(framework, sound, comment):
    for panel in framework.coding_frame.panels:
        panel.coding["sound"]["var"].set(sound)
        if "movement" in panel.coding:
            panel.coding["movement"]["var"].set("still")
    framework.coding_frame.comment.set(comment)


@tk_window
@pytest.mark.parametrize("layout", ["embedded", "detached"])
def test_back_with_resumed_observation_edit(launch, layout, session_files, scheme, monkeypatch):
    media, _, path, _ = session_files
    path.write_text(json.dumps({
        "code": scheme, "media": str(media), "times": [0, 3000], "comments": ["original"],
        "data": {"parent": {"sound": [0], "movement": [0]}, "child": {"sound": [0]}},
    }))
    saved = path.read_bytes()
    app = launch(layout)
    app.retrieve_session()
    assert app.info.read_data(path)
    framework = app.framework
    framework.spec_frame.person.set("Observer")
    framework.spec_frame.start_but.invoke()
    enter_sample(framework, "loud", "revised")
    app.update()

    window = app._history_window if layout == "detached" else app
    back = window.back_button if layout == "detached" else app._back_button
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    back.invoke()
    confirm.assert_called_once_with(
        "Back to main menu",
        "Your unsaved changes to this observation's codes or comment will be discarded. "
        "Return to the main menu?",
        parent=window, default="cancel",
    )
    assert app.framework is framework and app.time_step == 1
    editor = framework.coding_frame
    assert editor.comment.get() == "revised"
    assert all(panel.coding["sound"]["var"].get() == "loud" for panel in editor.panels)
    assert path.read_bytes() == saved

    back.invoke()
    app.update()
    assert app.home.winfo_viewable()
    assert path.read_bytes() == saved


@tk_window
@pytest.mark.parametrize("layout", ["embedded", "detached"])
@pytest.mark.parametrize("update", [False, True], ids=["first-record", "update-record"])
def test_back_after_failed_record(launch, layout, update, session_files, monkeypatch):
    from scyseqtools.encoder import infoframe

    media, code, path, _ = session_files
    app = launch(layout)
    app.start_session()
    assert app.info._load_media(str(media))
    assert app.make_coding_frame(code)
    framework = app.framework
    editor = framework.coding_frame
    framework.spec_frame.person.set("Observer")
    framework.spec_frame.start_but.invoke()
    app.control.step_play(0, 3000)
    app.update()

    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", lambda **kw: str(path))
    saved = None
    if update:
        enter_sample(framework, "quiet", "original")
        editor.record_but.invoke()
        saved = path.read_bytes()
        assert app.goto_recorded_step(1)

    enter_sample(framework, "loud", "draft")
    error = Mock()
    with monkeypatch.context() as fail:
        fail.setattr(infoframe, "write_text", Mock(side_effect=OSError("write failed")))
        fail.setattr(encoder.tkinter.messagebox, "showerror", error)
        editor.record_but.invoke()
    error.assert_called_once_with("Cannot save session", "write failed", parent=framework.winfo_toplevel())
    if update:
        assert path.read_bytes() == saved
    else:
        assert not path.exists()

    window = app._coding_window if layout == "detached" else app
    back = window.back_button if layout == "detached" else app._back_button
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    back.invoke()
    status = (
        "Your unsaved changes to this observation's codes or comment will be discarded."
        if update else
        "The current unrecorded observation will be discarded, including any code selections and comment."
    )
    confirm.assert_called_once_with(
        "Back to main menu", f"{status} Return to the main menu?", parent=window, default="cancel",
    )
    assert app.framework is framework and app.time_step == 1
    assert editor.comment.get() == "draft"
    assert all(panel.coding["sound"]["var"].get() == "loud" for panel in editor.panels)

    editor.record_but.invoke()
    saved = path.read_bytes()
    record = json.loads(saved)
    assert record["comments"] == ["draft"]
    assert record["data"]["child"]["sound"] == [1]
    back.invoke()
    app.update()
    assert confirm.call_args.args == ("Back to main menu", "Recorded observations are saved. Return to the main menu?")
    assert app.home.winfo_viewable()
    assert path.read_bytes() == saved


@tk_window
def test_record_filter_edit_and_reopen(launch, session_files, monkeypatch):
    media, code, path, player = session_files
    app = launch()
    app.start_session()
    assert app.info._load_media(str(media))
    assert app.make_coding_frame(code)
    history = app.code_history
    assert history.goto_button.instate(["disabled"])
    assert history.body.get("1.0", "end-1c") == ""
    frame = app.framework
    (status_label,) = app.coding_workspace.grid_slaves(row=0, column=0)
    close_guidance = "\nSafe to close or return to the main menu."
    assert status_label.cget("text") == ""
    status_height = status_label.winfo_reqheight()
    frame.spec_frame.person.set("Observer")
    frame.spec_frame.start_but.invoke()

    app.control.step_play(0, 3123)
    app.update()
    enter_sample(frame, "quiet", "first")
    monkeypatch.setattr(app, "choose_save_folder", Mock(side_effect=[None, path.parent]))
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", lambda **kw: str(path))
    frame.coding_frame.record_but.invoke()
    assert not path.exists() and not history.step_lines
    assert frame.coding_frame.comment.get() == "first"
    assert status_label.cget("text") == ""
    frame.coding_frame.record_but.invoke()
    assert list(history.step_lines) == [1]
    assert status_label.cget("text") == "Saved through 3.123 s." + close_guidance
    assert status_label.winfo_reqheight() == status_height

    app.control.step_play(0, 6123)
    app.update()
    enter_sample(frame, "loud", "second")
    frame.coding_frame.record_but.invoke()
    saved = path.read_bytes()
    assert json.loads(saved)["times"] == [0, 3123, 6123]
    assert status_label.cget("text") == "Saved through 6.123 s." + close_guidance
    shown = apply_filter(history, "Category: sound")
    assert shown.count("3.123") == shown.count("6.123") == 1
    assert shown.count("sound: quiet") == shown.count("sound: loud") == 2
    assert "movement" not in shown
    shown = apply_filter(history, "Value: quiet")
    assert "6.123" not in shown and history.goto_button.instate(["disabled"])
    assert app.time_step == 2
    app.update()
    click_text(history.body, "1.end-1c")
    assert history.selected_step == 1 and app.time_step == 2
    app.control.step_play(30)
    job = app.control._step_after_id
    history.goto_button.invoke()
    assert app.time_step == 1 and app.control.state == "paused"
    player.set_time.assert_called_with(3123)
    assert job not in app.tk.call("after", "info")
    assert frame.coding_frame.comment.get() == "first"
    parent = next(p for p in frame.coding_frame.panels if p.name == "parent")
    assert parent.coding["movement"]["var"].get() == "still"
    assert path.read_bytes() == saved
    assert status_label.cget("text") == "Saved through 6.123 s." + close_guidance
    still, quiet = parent.coding["movement"]["buttons"]
    quiet.invoke()
    assert status_label.cget("text") == "Saved through 6.123 s."
    still.invoke()
    assert status_label.cget("text") == "Saved through 6.123 s." + close_guidance

    apply_filter(history, "All")
    frame.coding_frame.comment.set("corrected")
    assert status_label.cget("text") == "Saved through 6.123 s."
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    click_text(history.body, "3.0")
    assert app.time_step == history.selected_step == 1
    assert frame.coding_frame.comment.get() == "corrected"
    with monkeypatch.context() as fail:
        fail.setattr(Path, "replace", Mock(side_effect=OSError("write failed")))
        fail.setattr(encoder.tkinter.messagebox, "showerror", Mock())
        frame.coding_frame.record_but.invoke()
    assert path.read_bytes() == saved and frame.has_edits()
    assert status_label.cget("text") == "Saved through 6.123 s."
    enter_sample(frame, "loud", "corrected")
    frame.coding_frame.record_but.invoke()
    assert not frame.has_edits()
    assert status_label.cget("text") == "Saved through 6.123 s." + close_guidance
    assert history.body.get("1.0", "end").count("3.123") == 1
    click_text(history.body, "3.0")
    assert frame.coding_frame.comment.get() == "second"
    app.control.step_play(0, 9123)
    app.update()
    enter_sample(frame, "quiet", "discard me")
    click_text(history.body, "1.0")
    assert app.time_step == 1 and app.control.times == [0, 3123, 6123]
    assert confirm.call_count == 2
    click_text(history.body, "3.0")
    app.control.step_play(0, 9123)
    app.update()
    enter_sample(frame, "quiet", "third")
    frame.coding_frame.record_but.invoke()
    record = json.loads(path.read_bytes())
    assert record["times"] == [0, 3123, 6123, 9123]
    assert record["comments"] == ["corrected", "second", "third"]
    assert record["data"]["child"]["sound"] == [1, 1, 0]
    assert status_label.cget("text") == "Saved through 9.123 s." + close_guidance

    apply_filter(history, "Site: parent")
    history.select(2)
    for detached in (True, False, True):
        app.info.detach_check.invoke()
        app.update()
        assert (history.winfo_toplevel() == app._history_window) == detached
        assert history.filter.get() == "Site: parent" and history.selected_step == 2
        assert status_label.winfo_toplevel() is (app._coding_window if detached else app)
        assert status_label.winfo_viewable()
        assert status_label.winfo_width() == status_label.winfo_reqwidth()
        assert status_label.winfo_y() + status_label.winfo_height() <= frame.winfo_y()
        assert status_label.winfo_x() < frame.winfo_x()
        assert status_label.cget("text") == "Saved through 9.123 s." + close_guidance
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", Mock(return_value=True))
    app._history_window.back_button.invoke()
    assert not history.winfo_exists()
    assert not frame.coding_frame.comment.trace_info()
    code.unlink()
    app.retrieve_session()
    saved = path.read_bytes()
    assert app.info.read_data(path)
    assert not status_label.winfo_exists()
    assert app.framework.save_status.get() == ""
    assert app.code_history.step_lines == {1: (1, 2), 2: (3, 4), 3: (5, 6)}
    assert app.goto_recorded_step(1) and app.context == "standard"
    assert app.framework.coding_frame.comment.get() == "corrected"
    assert str(app.framework.coding_frame.record_but["state"]) == "disabled"
    assert path.read_bytes() == saved


@tk_window
@pytest.mark.parametrize("times,expected", [
    ([0, 3127], [0, 3127]), ([127, 3127, 6127], [3127, 6127]), ([], [3000, 6000])
])
def test_resume_time_formats(launch, session_files, scheme, times, expected):
    media, code, path, player = session_files
    path.write_text(json.dumps({
        "code": scheme, "media": str(media), "times": times, "comments": ["first"],
        "data": {"parent": {"sound": [1, 0], "movement": [0, 1]}, "child": {"sound": [0, 1]}},
    }))
    code.write_text("{}")  # The on-disk definition has changed since recording.
    app = launch("detached")
    app.retrieve_session()
    original = path.read_bytes()
    assert app.info.read_data(path)
    assert path.read_bytes() == original
    assert list(app.code_history.times.values()) == expected
    assert app.goto_recorded_step(1)
    player.set_time.assert_called_with(expected[0])
    app.framework.spec_frame.person.set("Observer")
    app.framework.spec_frame.start_but.invoke()
    app.control.forward_but.invoke()
    player.set_time.assert_called_with(expected[1])
    assert app.framework.coding_frame.comment.get() == ""
    app.control.step_play(0, expected[1] + 3000)
    app.update()
    enter_sample(app.framework, "quiet", "continued")
    app.framework.coding_frame.record_but.invoke()
    saved = json.loads(path.read_bytes())
    assert saved["times"] == (times or [0, *expected]) + [expected[1] + 3000]
    assert saved["comments"] == ["first", "", "continued"]
    assert saved.get("timestamps_estimated", False) == (not times)


@tk_window
def test_long_history_keeps_scroll_position_across_layouts(launch, session_files, scheme):
    media, _, path, _ = session_files
    count = 80
    times = [345 + 500 * i for i in range(count)]
    path.write_text(json.dumps({
        "code": scheme, "media": str(media), "times": times,
        "data": {"child": {"sound": [0] * count},
                 "parent": {"movement": [1] * count, "sound": [0] * count}},
    }))
    app = launch()
    app.retrieve_session()
    assert app.info.read_data(path)
    history = app.code_history
    apply_filter(history, "Site: parent")
    app.geometry("1024x650")
    app.update()
    history.select(45, reveal=True)
    history.body.yview("40.0")
    app.update()
    first_line = history.body.index("@0,0").split(".")[0]
    assert first_line == "40"
    for _ in range(2):
        app.info.detach_check.invoke()
        app.update()
        assert history.selected_step == 45
        assert history.body.index("@0,0").split(".")[0] == first_line
        assert history.goto_button.winfo_viewable()


@tk_window
def test_resume_empty_history_and_record_first_step(launch, session_files, scheme):
    media, _, path, _ = session_files
    path.write_text(json.dumps({"code": scheme, "media": str(media), "data": {}}))
    app = launch()
    app.retrieve_session()
    assert app.info.read_data(path)
    history = app.code_history
    assert not history.times and history.goto_button.instate(["disabled"])
    assert "Site: child" in history.filter["values"]
    app.framework.spec_frame.person.set("Observer")
    app.framework.spec_frame.start_but.invoke()
    app.control.step_play(0, 3000)
    app.update()
    enter_sample(app.framework, "quiet", "first")
    app.framework.coding_frame.record_but.invoke()
    assert list(history.times.values()) == [3000]
    assert json.loads(path.read_bytes())["times"] == [0, 3000]


@tk_window
def test_legacy_samples_sharing_a_timestamp(launch, session_files, scheme):
    media, _, path, _ = session_files
    path.write_text(json.dumps({
        "code": scheme, "media": str(media), "times": [3000, 0, 3000],
        "comments": ["first at three", "at zero", "second at three"],
        "data": {"child": {"sound": [0, 1, 1]},
                 "parent": {"movement": [0, 1, 1], "sound": [1, 1, 0]}},
    }))
    app = launch()
    app.retrieve_session()
    assert app.info.read_data(path)
    history = app.code_history
    shown = history.body.get("1.0", "end")
    assert shown.index("0.000") < shown.index("3.000")
    assert shown.count("3.000") == 1
    history.select(3)
    assert tuple(map(str, history.body.tag_ranges("selected"))) == ("3.0", history.body.index("6.end"))
    history.goto_button.invoke()
    assert app.time_step == 3 and app.control.time == 3000
    assert app.framework.coding_frame.comment.get() == "second at three"
