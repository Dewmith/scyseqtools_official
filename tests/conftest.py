import sys
from unittest.mock import Mock

import pytest


@pytest.fixture
def check_open_export(monkeypatch):
    from scyseqtools.analyser import resultpanel

    def check(footer, report):
        assert report.is_file()
        assert footer.report_path == report
        assert footer.status.cget("text") == "Exported"
        assert footer.export_button.cget("text") == "Export again"
        browser = Mock(return_value=True)
        open_folder = Mock()
        with monkeypatch.context() as scoped:
            scoped.setattr(resultpanel.webbrowser, "open", browser)
            if sys.platform == "win32":
                scoped.setattr(resultpanel.os, "startfile", open_folder)
            else:
                scoped.setattr(resultpanel.subprocess, "Popen", open_folder)
            footer.open_report.invoke()
            footer.open_folder.invoke()
        browser.assert_called_once_with(report.resolve().as_uri())
        if sys.platform == "win32":
            open_folder.assert_called_once_with(report.parent)
        else:
            program = "open" if sys.platform == "darwin" else "xdg-open"
            open_folder.assert_called_once_with([program, str(report.parent)])

    return check


@pytest.fixture
def managed_project(tmp_path):
    from scyseqtools.encoder.project import Project

    root = tmp_path / "Study"
    root.mkdir()
    project = Project.new(root)
    return project.save(dict(
        project.spec,
        participants={"P001": {"folder": "Participant 1",
                               "sessions": {"S001": "Session 1", "S002": "Session 2"}}},
        raters={"R001": "Rater 1", "R002": "Rater 2"},
    ))


@pytest.fixture
def launch(tmp_path, monkeypatch, capsys):
    from scyseqtools.encoder import config, encoder

    settings = tmp_path / "settings"
    monkeypatch.setattr(config, "get_user_config_dir", lambda config_dir=None: settings)
    monkeypatch.setattr(config, "get_user_state_dir", lambda config_dir=None: settings)
    settings.mkdir()
    apps = []

    def open_encoder(layout="embedded"):
        (settings / config.CONFIG_FILENAME).write_text(
            f"[application]\nencoder_layout = {layout}\ndefault_cwd = {tmp_path}\n",
            encoding="utf-8",
        )
        # Tcl caches Windows standard handles for the interpreter's lifetime.
        with capsys.disabled():
            app = encoder.Application()
        apps.append(app)
        app.update()
        return app

    yield open_encoder
    for app in apps:
        if app.tk.call("info", "commands", "."):
            app.quit_session()
