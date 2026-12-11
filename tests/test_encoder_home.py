import json
import os
import sys
from unittest.mock import Mock

import pytest

from scyseqtools import applicationmenu
from scyseqtools.encoder import config, encoder, playercontrol
from scyseqtools.encoder.playerbackends import PlayerBackendError
from scyseqtools.encoder.project import DESCRIPTOR


pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="Tk window tests require a display",
)


@pytest.mark.parametrize("dpi", [96, 144], ids=["100-percent", "150-percent"])
def test_home_layout_and_keyboard_order(launch, dpi, monkeypatch):
    home_class = encoder.EncoderHome

    def scaled_home(master):
        master.tk.call("tk", "scaling", dpi / 72)
        return home_class(master)

    monkeypatch.setattr(encoder, "EncoderHome", scaled_home)
    app = launch()
    assert app.title() == "scyseqtools"
    assert app.menu.index("end") == 0
    assert app.menu.entrycget(0, "label") == "Help"

    heading, project_row, *buttons = app.home.winfo_children()
    assert heading.cget("text") == "scyseqtools"
    assert [button.cget("text") for button in buttons] == [
        "Define a new code", "Start a new session", "Retrieve a session",
    ]
    assert len({button.winfo_width() for button in buttons}) == 1
    for widget in (heading, project_row, *buttons):
        x = widget.winfo_rootx() - app.winfo_rootx()
        y = widget.winfo_rooty() - app.winfo_rooty()
        assert widget.winfo_viewable()
        assert 0 <= x <= app.winfo_width() - widget.winfo_width()
        assert 0 <= y <= app.winfo_height() - widget.winfo_height()
    open_project, new_project = project_row.winfo_children()[1:3]
    order = [open_project, new_project, *buttons]
    for current, following in zip(order, order[1:] + order[:1]):
        assert current.tk_focusNext() == following

    app.tk.call(app.protocol("WM_DELETE_WINDOW"))
    assert not app.tk.call("info", "commands", ".")


def test_saving_code_returns_to_home(launch, tmp_path, monkeypatch):
    app = launch()
    app.home.buttons[0].invoke()
    app.update()
    assert not app.home.winfo_ismapped()
    form = app.newcode
    fixed = form.discontinuous
    form.project_name.set("Observation")
    form.description_text.insert("1.0", "Example")
    fixed.period.set("2")
    fixed.tmpcode.set("movement")
    fixed.tmpitems.set("still, moving")
    fixed.code_button.invoke()
    fixed.tmpsite.set("Participant")
    fixed.codelist.selection_set(0)
    fixed.site_button.invoke()
    code_file = tmp_path / "observation.jod"
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", lambda **kw: str(code_file))
    monkeypatch.setattr(encoder.tkinter.messagebox, "showerror",
                        lambda _title, message, **_kwargs: pytest.fail(message))
    confirm = Mock(return_value=False)
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    form.save_button.invoke()
    app.update()

    assert code_file.is_file()
    codebook = json.loads(code_file.read_text(encoding="utf-8"))
    assert codebook["period"] == 2
    assert codebook["codes"] == {"movement": ["still", "moving"]}
    assert codebook["sites"] == {"Participant": ["movement"]}
    assert not form.winfo_exists()
    assert app.home.winfo_viewable()
    assert app.focus_lastfor() == app.home.open_project
    confirm.assert_not_called()

    app.start_session()
    assert app.make_coding_frame(code_file)
    assert app.framework.player_mode.get() == "regular"
    assert float(app.framework.period_display.get()) == 2
    assert app.framework.encoding == {"Participant": {"movement": ["still", "moving"]}}


def back_button(window):
    button, = window.grid_slaves(row=0, column=0)
    assert button.cget("text") == "Back to main menu"
    assert button.winfo_viewable()
    return button


@pytest.mark.parametrize("layout", ["embedded", "detached"])
def test_back_from_unstarted_workflows(launch, layout, monkeypatch):
    app = launch(layout)
    directory = app.browse_folder()
    confirm = Mock(return_value=False)
    choose_directory = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    monkeypatch.setattr(encoder.filedialog, "askdirectory", choose_directory)
    for action in app.home.buttons:
        action.invoke()
        app.update()
        back_button(app).invoke()
        app.update()
        assert app.home.winfo_viewable()
        assert app.browse_folder() == directory
        assert app.title() == "scyseqtools"
        assert app.focus_lastfor() == app.home.open_project
    confirm.assert_not_called()
    choose_directory.assert_not_called()


def test_back_with_unsaved_code(launch, monkeypatch):
    app = launch()
    app.new_code()
    app.update()
    app.newcode.discontinuous.tmpitems.set("draft")
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    back_button(app).invoke()
    assert app.newcode.discontinuous.tmpitems.get() == "draft"
    back_button(app).invoke()
    app.update()
    assert confirm.call_count == 2
    assert app.home.winfo_viewable()
    app.new_code()
    assert not app.newcode.has_input()


@pytest.mark.parametrize("layout,origin", [
    ("embedded", "Information"), ("detached", "Information"),
    ("detached", "Control"), ("detached", "Coding framework"), ("detached", "Video"),
])
@pytest.mark.parametrize("resume", [False, True], ids=["new", "retrieved"])
def test_back_during_playback(launch, tmp_path, monkeypatch, layout, origin, resume):
    app = launch(layout)
    player = Mock()
    player.get_length.return_value = 60000
    player.get_time.return_value = 0
    backend = Mock(return_value=player)
    monkeypatch.setattr(playercontrol, "create_player_backend", backend)
    has_video = layout == "embedded" or origin == "Video"
    tracks = {"Video", "Audio"} if has_video else {"Audio"}
    monkeypatch.setattr(encoder.U, "media_track_types", lambda filename: tracks)
    media = tmp_path / ("clip.mp4" if has_video else "clip.wav")
    media.touch()
    code = tmp_path / "scheme.jod"
    scheme = {"filename": code.as_posix(), "codes": {"gaze": ["away"]},
              "sites": {"Observer": ["gaze"]}, "period": 1}
    code.write_text(json.dumps(scheme))
    data = tmp_path / "session.cdx"
    saved = json.dumps({"code": scheme, "media": media.as_posix(), "times": [0, 1000],
                        "data": {"Observer": {"gaze": [0]}}, "comments": ["first"]})
    data.write_text(saved)
    if resume:
        app.home.buttons[2].invoke()
        choose_file = Mock(return_value=data.as_posix())
        monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose_file)
        app.info.data_load.invoke()
        choose_file.assert_called_once()
        assert app.recorded_steps == {1}
        assert app.framework.coding_comments == ["first"]
        assert set(app.code_history.step_lines) == {1}
    else:
        app.home.buttons[1].invoke()
        choose_file = Mock(side_effect=[media.as_posix(), code.as_posix()])
        monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose_file)
        app.info.media_load.invoke()
        app.update()
        assert app.control.winfo_viewable()
        assert app.control.state == "paused"
        assert app.framework is app.code_history is None
        if has_video:
            assert app.video_surface.winfo_viewable()
            preview_id = app.video_surface.winfo_id()
        else:
            assert app.video_surface is None
        app.info.code_load.invoke()
        assert app.state["code_loaded"]
        if has_video:
            assert app.video_surface.winfo_id() == preview_id
    app.update()
    assert app.framework.winfo_viewable() and app.code_history.winfo_viewable()
    assert (app.framework.winfo_toplevel() is app._coding_window) == (layout == "detached")
    assert (app.code_history.winfo_toplevel() is app._history_window) == (layout == "detached")
    window = {"Information": app, "Control": app._control_window,
              "Coding framework": app._coding_window, "Video": app._video_window}[origin]
    windows = [w for w in (app._control_window, app._coding_window, app._video_window,
                           app._history_window) if w]
    surface_id = app.video_surface.winfo_id() if has_video else None
    control = app.control
    control.step_play(30)
    job = control._step_after_id
    control.step_play(30)
    assert control._step_after_id == job
    for detached in (layout == "embedded", layout == "detached"):
        app.info.detach_check.invoke()
        app.update()
        assert app.info.detach_windows.get() == detached
        assert all(w.winfo_toplevel() is (w if detached else app) for w in windows)
        if has_video:
            assert app.video_surface.winfo_id() == surface_id
        assert app.control is control and control._step_after_id == job
        assert job in app.tk.call("after", "info")
    backend.assert_called_once_with("vlc", media.as_posix(), surface_id)
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(encoder.tkinter.messagebox, "askokcancel", confirm)
    button = back_button(window)
    button.invoke()
    status = "Recorded observations are saved." if resume else "No observations have been recorded yet."
    confirm.assert_called_once_with(
        "Back to main menu", f"{status} Return to the main menu?", parent=window, default="cancel",
    )
    assert control.state == "s_playing"
    player.close.assert_not_called()
    button.invoke()
    app.update()
    player.close.assert_called_once_with()
    assert job not in app.tk.call("after", "info")
    assert all(not w.winfo_exists() for w in windows)
    assert app.home.winfo_viewable()
    assert app.focus_lastfor() == app.home.open_project
    assert data.read_text() == saved
    assert json.loads(code.read_text()) == scheme
    app.start_session()
    assert not any(app.state.values())
    assert app.container["data"] == {} and app.container["times"] == []
    assert not app.recorded_steps
    assert app.context == "standard" and app.time_step is None


@pytest.mark.parametrize("layout", ["embedded", "detached"])
@pytest.mark.parametrize("action,states", [
    ("Start a new session", ("normal", "disabled", "disabled")),
    ("Retrieve a session", ("disabled", "disabled", "normal")),
])
def test_session_buttons_open_the_selected_workflow(launch, layout, action, states):
    app = launch(layout)
    app.geometry("900x650")
    app.update()
    button = next(b for b in app.home.buttons if b.cget("text") == action)
    button.invoke()
    app.update()
    assert not app.home.winfo_ismapped()
    assert app.info.winfo_viewable()
    assert app.info.detach_windows.get() == (layout == "detached")
    assert tuple(app.info.player_select.cget("values")) == ("VLC", "MPV")
    assert app.info.player_select.instate(["readonly", "!disabled"])
    assert app.info.player_select.winfo_rooty() < app.info.media_load.winfo_rooty()
    assert tuple(str(b.cget("state")) for b in
                 (app.info.media_load, app.info.code_load, app.info.data_load)) == states
    for detached in (layout == "detached", layout != "detached", layout == "detached"):
        assert app.info.detach_windows.get() == detached
        assert set(app.grid_slaves()) == {back_button(app), app.info}
        assert app.control is app.video_surface is app.coding_workspace is app.code_history is None
        assert app.winfo_width() == app.winfo_reqwidth()
        assert app.winfo_height() == app.winfo_reqheight()
        app.info.detach_check.invoke()
        app.update()
    app.tk.call(app.protocol("WM_DELETE_WINDOW"))
    assert not app.tk.call("info", "commands", ".")


def select_player(info, name):
    info.player_select.set(name)
    info.player_select.event_generate("<<ComboboxSelected>>")


@pytest.mark.parametrize("resume", [False, True], ids=["new", "retrieved"])
def test_explicit_player_is_remembered_after_a_successful_load(launch, tmp_path, managed_project,
                                                               monkeypatch, resume):
    media = tmp_path / "clip.wav"
    media.touch()
    cdx = tmp_path / "session.cdx"
    record = json.dumps({
        "media": media.as_posix(), "times": [0, 1000], "data": {"Observer": {"gaze": [0]}},
        "code": {"codes": {"gaze": ["away"]}, "sites": {"Observer": ["gaze"]}, "period": 1},
    })
    cdx.write_text(record)
    player = Mock()
    player.get_length.return_value = 60000
    backend = Mock(return_value=player)
    monkeypatch.setattr(playercontrol, "create_player_backend", backend)
    monkeypatch.setattr(encoder.U, "media_track_types", lambda _: {"Audio"})
    monkeypatch.setattr(encoder.filedialog, "askopenfilename",
                        Mock(return_value=(cdx if resume else media).as_posix()))
    app = launch()
    app.home.buttons[2 if resume else 1].invoke()
    app.update()
    preference = tmp_path / "settings" / config.PLAYER_FILENAME
    assert app.info.player_select.get() == "VLC"

    select_player(app.info, "MPV")
    backend.assert_not_called()
    assert not preference.exists()
    (app.info.data_load if resume else app.info.media_load).invoke()
    backend.assert_called_once_with("mpv", media.as_posix(), None)
    assert app.info.player_select.instate(["disabled"])
    assert preference.read_text(encoding="utf-8") == "mpv"
    assert cdx.read_text() == record
    app.quit_session()

    (managed_project.root / config.CONFIG_FILENAME).write_text("[playercontrol]\nbackend = vlc\n")
    restarted = launch()
    restarted.project = managed_project
    restarted.retrieve_session()
    assert restarted.info.player_select.get() == "MPV"


@pytest.mark.parametrize("personal, project, saved, expected", [
    (None, None, None, "VLC"),
    ("mpv", None, None, "MPV"),
    ("mpv", "vlc", None, "VLC"),
    ("vlc", "mpv", "unsupported", "MPV"),
    ("mpv", None, "", "MPV"),
])
def test_player_default_uses_config_precedence(launch, managed_project, tmp_path, monkeypatch,
                                               personal, project, saved, expected):
    app = launch()
    app.project = managed_project
    settings = tmp_path / "settings"
    if personal:
        (settings / config.CONFIG_FILENAME).write_text(f"[playercontrol]\nbackend = {personal}\n")
    if project:
        (managed_project.root / config.CONFIG_FILENAME).write_text(f"[playercontrol]\nbackend = {project}\n")
    preference = settings / config.PLAYER_FILENAME
    if saved is not None:
        preference.write_text(saved)
    media_dir = managed_project.root / "media" / "Participant 1" / "Session 1"
    media_dir.mkdir(parents=True)
    media = media_dir / "clip.wav"
    media.touch()
    player = Mock()
    player.get_length.return_value = 60000
    backend = Mock(return_value=player)
    monkeypatch.setattr(playercontrol, "create_player_backend", backend)
    monkeypatch.setattr(encoder.U, "media_track_types", lambda _: {"Audio"})
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", Mock(return_value=media.as_posix()))

    app.start_session()
    assert app.info.player_select.get() == expected
    app.info.media_load.invoke()
    backend.assert_called_once_with(expected.lower(), media.as_posix(), None)
    if saved is None:
        assert not preference.exists()
    else:
        assert preference.read_text(encoding="utf-8") == saved


def test_new_session_can_retry_media_and_code_imports(launch, tmp_path, monkeypatch):
    app = launch()
    app.home.buttons[1].invoke()
    app.update()
    select_player(app.info, "MPV")
    media = tmp_path / "clip.mp4"
    media.touch()
    code = tmp_path / "scheme.jod"
    broken_code = tmp_path / "broken.jod"
    scheme = {"codes": {"gaze": ["away"]}, "sites": {"Observer": ["gaze"]}}
    broken_code.write_text(json.dumps(scheme))  # Missing the playback period.
    code.write_text(json.dumps(dict(scheme, period=1)))
    choose = Mock(side_effect=["", str(media), str(media), "", str(broken_code), str(code)])
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose)
    monkeypatch.setattr(encoder.U, "media_track_types", lambda _: {"Video"})
    player = Mock()
    player.get_length.return_value = 60000
    backend = Mock(side_effect=[PlayerBackendError("MPV could not load libmpv."), player])
    monkeypatch.setattr(playercontrol, "create_player_backend", backend)
    errors = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "showerror", errors)

    for _ in range(2):
        app.info.media_load.invoke()
        assert app.control is app.video_surface is None
        assert app.info.media_load.instate(["!disabled"])
        assert app.info.player_select.instate(["readonly", "!disabled"])
        assert not (tmp_path / "settings" / config.PLAYER_FILENAME).exists()
        assert not any(app.state.values())
    errors.assert_called_once()
    assert "MPV" in errors.call_args.args[1]

    select_player(app.info, "VLC")
    app.info.media_load.invoke()
    assert app.info.player_select.instate(["disabled"])
    control = app.control
    surface = app.video_surface
    for _ in range(2):
        app.info.code_load.invoke()
        assert app.control is control and app.video_surface is surface
        assert app.framework is app.coding_workspace is app.code_history is None
        assert not app.container["code"] and not app.info.code_file.get()
        assert app.info.code_load.instate(["!disabled"])
    assert errors.call_count == 2

    app.info.code_load.invoke()
    app.update()
    assert app.framework.winfo_viewable() and app.code_history.winfo_viewable()
    assert app.control is control and app.video_surface is surface
    assert backend.call_count == 2
    assert [call.args[0] for call in backend.call_args_list] == ["mpv", "vlc"]
    player.close.assert_not_called()


@pytest.mark.parametrize("layout", ["embedded", "detached"])
def test_retrieve_session_can_retry_after_a_failed_restore(launch, tmp_path, monkeypatch, layout):
    app = launch(layout)
    app.home.buttons[2].invoke()
    app.update()
    select_player(app.info, "MPV")
    media = tmp_path / "relocated.wav"
    media.touch()
    code = tmp_path / "relocated.jod"
    scheme = {"codes": {"gaze": ["away"]}, "sites": {"Observer": ["gaze"]}}
    code.write_text(json.dumps(dict(scheme, period=1)))
    broken = tmp_path / "broken.cdx"
    broken.write_text(json.dumps({"media": str(media), "code": scheme}))
    bad_times = tmp_path / "bad-times.cdx"
    bad_times.write_text(json.dumps({"media": str(media), "code": dict(scheme, period=1),
                                     "times": [0, "bad time"], "data": {"Observer": {"gaze": [0]}}}))
    saved = tmp_path / "session.cdx"
    saved.write_text(json.dumps({"media": str(tmp_path / "missing.wav"),
                                 "code": {"filename": str(tmp_path / "missing.jod")},
                                 "times": [0, 1000], "data": {"Observer": {"gaze": [0]}},
                                 "comments": ["first"]}))
    choose = Mock(side_effect=[str(broken), str(bad_times), str(saved), str(code), "",
                               str(saved), str(code), str(media)])
    monkeypatch.setattr(encoder.filedialog, "askopenfilename", choose)
    monkeypatch.setattr(encoder.U, "media_track_types", lambda _: {"Audio"})
    failed_codebook, failed_times, player = Mock(), Mock(), Mock()
    for candidate in (failed_codebook, failed_times, player):
        candidate.get_length.return_value = 60000
    backend = Mock(side_effect=[failed_codebook, failed_times, player])
    monkeypatch.setattr(playercontrol, "create_player_backend", backend)
    errors = Mock()
    monkeypatch.setattr(encoder.tkinter.messagebox, "showerror", errors)

    for _ in range(3):
        app.info.data_load.invoke()
        app.update()
        assert set(app.grid_slaves()) == {back_button(app), app.info}
        assert app.control is app.framework is app.code_history is None
        assert not app.info.media_file.get() and not any(app.state.values())
        assert app.info.data_load.instate(["!disabled"])
        assert app.info.player_select.instate(["readonly", "!disabled"])
        assert not (tmp_path / "settings" / config.PLAYER_FILENAME).exists()
    failed_codebook.close.assert_called_once_with()
    failed_times.close.assert_called_once_with()
    assert errors.call_count == 2

    select_player(app.info, "VLC")
    app.info.data_load.invoke()
    app.update()
    assert app.info.data_load.instate(["disabled"])
    assert app.info.player_select.instate(["disabled"])
    assert app.control.winfo_viewable() and app.video_surface is None
    assert app.framework.winfo_viewable() and app.code_history.winfo_viewable()
    assert app.framework.coding_comments == ["first"]
    assert set(app.code_history.step_lines) == {1}
    assert [call.args[0] for call in backend.call_args_list] == ["mpv", "mpv", "vlc"]
    player.close.assert_not_called()


def test_cancel_first_save_keeps_session_open(launch, tmp_path, monkeypatch):
    choose_directory = Mock(return_value="")
    choose_filename = Mock(return_value="")
    monkeypatch.setattr(encoder.filedialog, "askdirectory", choose_directory)
    monkeypatch.setattr(encoder.filedialog, "asksaveasfilename", choose_filename)
    app = launch()
    assert app.home.winfo_viewable()
    app.start_session()
    choose_directory.assert_not_called()

    assert app.info.save_data(app.container, app) is False
    choose_directory.assert_not_called()
    choose_filename.assert_called_once()
    assert choose_filename.call_args.kwargs["initialdir"] == tmp_path
    app.update()
    assert app.info.winfo_viewable()
    assert app.info.session_path is None
    assert not (tmp_path / "settings" / config.CWD_FILENAME).exists()
    assert not (tmp_path / "data").exists()


def test_open_project_restore_and_switch(launch, managed_project, tmp_path, monkeypatch):
    folder = tmp_path / "Other study"
    folder.mkdir()
    choose = Mock(side_effect=[str(managed_project.root), "", str(folder)])
    monkeypatch.setattr(encoder.filedialog, "askdirectory", choose)
    app = launch()
    app.home.open_project.invoke()
    assert app.project.id == managed_project.id
    assert str(managed_project.root) in app.home.project_status.cget("text")
    app.quit_session()

    app = launch()
    assert app.project.id == managed_project.id
    app.home.open_project.invoke()
    assert app.project.id == managed_project.id

    def complete_setup(parent, draft, **kwargs):
        assert draft.root == folder
        assert not (folder / DESCRIPTOR).exists()
        return Mock(result=draft.save(draft.spec))

    monkeypatch.setattr(encoder, "ProjectDetails", complete_setup)
    app.home.open_project.invoke()
    assert app.project.root == folder
    assert (folder / DESCRIPTOR).is_file()
    app.home.close_project.invoke()
    assert app.project is None
    app.quit_session()
    assert launch().project is None


def test_help_menu_on_home_screen_and_in_session(launch, monkeypatch):
    app = launch()
    open_tab = Mock(return_value=True)
    monkeypatch.setattr(applicationmenu.webbrowser, "open_new_tab", open_tab)
    destinations = [
        ("Report issue", "https://github.com/scyseq-tools/scyseqtools/issues/new"),
        ("About", "https://github.com/scyseq-tools/scyseqtools#readme"),
    ]

    def check_menu():
        menu_bar = app.nametowidget(app.cget("menu"))
        menu = app.nametowidget(menu_bar.entrycget("Help", "menu"))
        assert menu.index("end") == len(destinations) - 1
        for index, (label, url) in enumerate(destinations):
            assert menu.entrycget(index, "label") == label
            menu.invoke(index)
            open_tab.assert_called_once_with(url)
            open_tab.reset_mock()

    assert app.home.winfo_viewable()
    check_menu()
    app.start_session()
    app.update()
    assert app.info.winfo_viewable()
    check_menu()


@pytest.mark.parametrize("error,copy_link", [
    (None, True),
    (applicationmenu.webbrowser.Error("No browser available"), False),
    (OSError("Browser launch failed"), True),
])
def test_help_link_browser_failure(monkeypatch, error, copy_link):
    app = Mock()
    open_tab = Mock(return_value=False, side_effect=error)
    ask_copy = Mock(return_value=copy_link)
    monkeypatch.setattr(applicationmenu.webbrowser, "open_new_tab", open_tab)
    monkeypatch.setattr(applicationmenu.messagebox, "askyesno", ask_copy)

    applicationmenu._open_project_page(app, "/issues/new")

    url = "https://github.com/scyseq-tools/scyseqtools/issues/new"
    open_tab.assert_called_once_with(url)
    ask_copy.assert_called_once()
    assert url in ask_copy.call_args.args[1]
    assert ask_copy.call_args.kwargs["parent"] is app
    if copy_link:
        app.clipboard_clear.assert_called_once_with()
        app.clipboard_append.assert_called_once_with(url)
    else:
        app.clipboard_clear.assert_not_called()
        app.clipboard_append.assert_not_called()
