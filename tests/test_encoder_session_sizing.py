import os
import sys
from unittest.mock import Mock

import pytest

from scyseqtools.encoder import encoder, playercontrol


pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="Tk window tests require a display",
)


@pytest.fixture
def detached_session(launch, tmp_path, monkeypatch):
    player = Mock(get_length=Mock(return_value=60_000), get_time=Mock(return_value=0))
    monkeypatch.setattr(playercontrol, "create_player_backend", Mock(return_value=player))

    def unexpected_dialog(title, message, **kwargs):
        pytest.fail(f"Unexpected dialog {title!r}: {message}")

    for name in ("showerror", "showwarning"):
        monkeypatch.setattr(encoder.tkinter.messagebox, name, unexpected_dialog)

    def load(dpi=96, sites=("Participant", "Partner")):
        app = launch("detached")
        app.tk.call("tk", "scaling", dpi / 72)
        app.start_session()
        assert app.make_media_player(tmp_path / "clip.mp4", has_video=True)
        code = tmp_path / "movement.jod"
        assert app.make_coding_frame(code, {
            "filename": str(code), "period": 3,
            "codes": {"movement": ["moving", "still", "out of view"]},
            "sites": {site: ["movement"] for site in sites},
        })
        app.update()
        return app, player

    return load


def size(widget):
    return widget.winfo_width(), widget.winfo_height()


def requested_size(widget):
    return widget.winfo_reqwidth(), widget.winfo_reqheight()


def resize(window, width, height):
    window.tk.call("wm", "geometry", window, f"{width}x{height}")
    window.update()


def assert_visible_inside(widget, viewport):
    x = widget.winfo_rootx() - viewport.winfo_rootx()
    y = widget.winfo_rooty() - viewport.winfo_rooty()
    assert widget.winfo_viewable()
    assert 0 <= x <= viewport.winfo_width() - widget.winfo_width()
    assert 0 <= y <= viewport.winfo_height() - widget.winfo_height()


@pytest.mark.parametrize("dpi", [96, 144], ids=["100-percent", "150-percent"])
def test_detached_session_controls_grow_independently_and_return_to_compact(detached_session, dpi):
    app, player = detached_session(dpi)
    control_window = app._control_window
    coding_window = app._coding_window
    control_size = size(control_window)
    coding_size = size(coding_window)
    control_widgets = (app.control.play_but, app.control.period_ent, app.control.mode_check,
                       control_window.back_button)
    coding_widgets = (app.framework.spec_frame.date_ent, app.framework.spec_frame.start_but,
                      app.framework.coding_frame.panels[0].coding["movement"]["buttons"][0])
    control_compact = [requested_size(widget) for widget in control_widgets]
    coding_compact = [requested_size(widget) for widget in coding_widgets]
    info_compact = requested_size(app.info.detach_check)
    history_compact = requested_size(app.code_history.goto_button)
    video_size = size(app.video_surface)

    resize(control_window, control_size[0] * 2, control_size[1] * 2)
    for widget, (width, height) in zip(control_widgets, control_compact):
        assert widget.winfo_reqwidth() > width and widget.winfo_reqheight() > height
    indicator = app.control.mode_check.cget("image")
    assert app.tk.call("image", "width", indicator) > app.winfo_pixels("10p")
    assert app.control.mode_check.cget("selectimage")
    app.control.mode_check.invoke()
    assert app.control.mode == "regular"
    assert [requested_size(widget) for widget in coding_widgets] == coding_compact
    assert_visible_inside(app.control.time_ent, app.control.master)
    assert app.control.master.xview() == app.control.master.yview() == (0.0, 1.0)

    app.control.step_play(30)
    playback_job = app.control._step_after_id
    resize(coding_window, coding_size[0] * 3 // 2, coding_size[1] * 3 // 2)
    for widget, (width, height) in zip(coding_widgets, coding_compact):
        assert widget.winfo_reqwidth() > width and widget.winfo_reqheight() > height
        assert_visible_inside(widget, app.coding_workspace.master)
    assert requested_size(app.info.detach_check) == info_compact
    assert requested_size(app.code_history.goto_button) == history_compact
    assert size(app.video_surface) == video_size

    resize(control_window, *control_size)
    assert [requested_size(widget) for widget in control_widgets] == control_compact
    assert app.control.mode_check.cget("indicatoron")
    assert not str(app.control.mode_check.cget("image"))
    assert app.control.mode == "regular"
    assert app.control._step_after_id == playback_job
    assert app.control.state == "s_playing"
    player.play.assert_called_once_with()

    app.info.detach_check.invoke()
    app.update()
    assert app.framework.winfo_toplevel() is app
    assert [requested_size(widget) for widget in coding_widgets] == coding_compact
    assert not control_window.back_button.winfo_ismapped()
    assert app.control._step_after_id == playback_job


def test_small_detached_coding_can_scroll_without_losing_edits(detached_session, monkeypatch):
    sites = tuple(f"Observation site {number}" for number in range(1, 7))
    app, _ = detached_session(sites=sites)
    framework = app.framework
    framework.spec_frame.person.set("Observer")
    framework.spec_frame.start_but.invoke()
    app.control.step_play(0, 3000)
    app.update()
    for panel in framework.coding_frame.panels:
        panel.coding["movement"]["buttons"][0].invoke()
    form = framework.coding_frame
    form.comment.set("Pending observation")
    compact_entry = requested_size(form.comment_ent)

    window = app._coding_window
    viewport = app.coding_workspace.master
    resize(window, 280, 160)
    assert viewport.xview()[1] < 1 and viewport.yview()[1] < 1
    assert requested_size(form.comment_ent)[1] == compact_entry[1]
    viewport.event_generate("<MouseWheel>", delta=-120)
    app.update()
    assert viewport.yview()[0] > 0
    viewport.yview_moveto(0)
    form.comment_ent.focus_force()
    app.update()
    assert viewport.yview()[0] > 0
    assert form.comment_ent.winfo_rooty() + form.comment_ent.winfo_height() <= (
        viewport.winfo_rooty() + viewport.winfo_height()
    )
    assert_visible_inside(window.back_button, window)

    app.info.detach_check.invoke()
    app.update()
    assert framework.has_edits()
    assert form.comment.get() == "Pending observation"
    save = Mock(return_value=True)
    monkeypatch.setattr(app.info, "save_data", save)
    form.record_but.invoke()
    save.assert_called_once()
    assert app.container["comments"] == ["Pending observation"]
    assert app.container["data"] == {site: {"movement": [0]} for site in sites}
