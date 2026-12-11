import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scyseqtools.encoder import newcode
from scyseqtools.encoder.project import Selection


@pytest.fixture
def save_form(tmp_path, monkeypatch):
    # Call the real save handler with widget values, without opening a Tk window.
    form = SimpleNamespace(
        project_name=Mock(get=Mock(return_value="  Observation study  ")),
        description_text=Mock(
            get=Mock(return_value="  Observations with accents: é.\nSecond line.  ")
        ),
        discontinuous=SimpleNamespace(
            period=Mock(get=Mock(return_value="2.5")),
            codes={"gaze": ["absent", "present"]},
            sites={"Participant": ["gaze"]},
            has_unfinished=Mock(return_value=False),
        ),
        continuous=SimpleNamespace(has_input=Mock(return_value=False)),
        application=SimpleNamespace(project=None, browse_folder=Mock(return_value=tmp_path),
                                    finish_new_code=Mock()),
    )
    form._project_fields = lambda: (form.project_name.get(), form.description_text.get(), Selection())
    dialogs = SimpleNamespace(
        error=Mock(),
        info=Mock(),
        overwrite=Mock(return_value=False),
        save=Mock(return_value=str(tmp_path / "framework")),
    )
    monkeypatch.setattr(newcode.messagebox, "showerror", dialogs.error)
    monkeypatch.setattr(newcode.messagebox, "showinfo", dialogs.info)
    monkeypatch.setattr(newcode.messagebox, "askyesno", dialogs.overwrite)
    monkeypatch.setattr(newcode.filedialog, "asksaveasfilename", dialogs.save)
    return form, dialogs


def assert_invalid_submission(form, dialogs, tmp_path):
    newcode.NewCode._save_discontinuous(form)

    dialogs.error.assert_called_once()
    title, message = dialogs.error.call_args.args
    assert title == "Invalid coding framework"
    dialogs.save.assert_not_called()
    form.application.browse_folder.assert_not_called()
    dialogs.info.assert_not_called()
    form.application.finish_new_code.assert_not_called()
    assert not list(tmp_path.iterdir())
    return message


@pytest.mark.parametrize("field", ["project_name", "description_text"])
@pytest.mark.parametrize("value", ["", " \t\n "])
def test_blank_required_text_prevents_saving(field, value, save_form, tmp_path):
    form, dialogs = save_form
    getattr(form, field).get.return_value = value

    message = assert_invalid_submission(form, dialogs, tmp_path)

    expected = "name of the project" if field == "project_name" else "description"
    assert expected in message
    assert getattr(form, field).get.return_value == value


@pytest.mark.parametrize(
    "field, expected",
    [("codes", "at least one code"), ("sites", "at least one recording site")],
)
def test_missing_recorded_definitions_prevent_saving(
    field, expected, save_form, tmp_path
):
    form, dialogs = save_form
    setattr(form.discontinuous, field, {})

    message = assert_invalid_submission(form, dialogs, tmp_path)

    assert expected in message


@pytest.mark.parametrize(
    "period", ["", " \t ", "not a number", "0", "-1", "inf", "-inf", "NaN", "1e999"]
)
def test_invalid_regular_period_prevents_saving(period, save_form, tmp_path):
    form, dialogs = save_form
    form.discontinuous.period.get.return_value = period

    message = assert_invalid_submission(form, dialogs, tmp_path)

    assert "period" in message


def test_all_validation_errors_appear_in_one_dialog(save_form, tmp_path):
    form, dialogs = save_form
    form.project_name.get.return_value = ""
    form.description_text.get.return_value = ""
    form.discontinuous.period.get.return_value = "invalid"
    form.discontinuous.codes = {}
    form.discontinuous.sites = {}

    message = assert_invalid_submission(form, dialogs, tmp_path)

    assert len(message.splitlines()) == 5
    for expected in (
        "name of the project", "description", "period", "at least one code",
        "at least one recording site",
    ):
        assert expected in message


def test_valid_fixed_interval_framework_saves_json_and_html(save_form, tmp_path):
    form, dialogs = save_form
    newcode.NewCode._save_discontinuous(form)

    dialogs.error.assert_not_called()
    dialogs.info.assert_not_called()
    dialogs.save.assert_called_once()
    assert dialogs.save.call_args.kwargs["initialdir"] == tmp_path
    assert dialogs.save.call_args.kwargs["defaultextension"] == ".jod"
    assert {path.name for path in tmp_path.iterdir()} == {"framework.jod", "framework.html"}
    saved_path = tmp_path / "framework.jod"
    specs = json.loads(saved_path.read_text(encoding="utf-8"))
    assert set(specs) == {
        "date", "version", "project", "description", "period", "codes", "sites",
        "filename",
    }
    assert specs["date"]
    assert specs["version"] == newcode.VERSION
    assert specs["project"] == form.project_name.get.return_value
    assert specs["description"] == form.description_text.get.return_value
    assert specs["period"] == 2.5
    assert specs["codes"] == form.discontinuous.codes
    assert specs["sites"] == form.discontinuous.sites
    assert specs["filename"] == str(saved_path)
    html = (tmp_path / "framework.html").read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert specs["project"] in html
    assert specs["description"] in html
    assert "Regular coding" in html
    assert "2.5 seconds" in html
    form.application.finish_new_code.assert_called_once_with()


def test_cancel_save_keeps_form_open_without_writing_files(save_form, tmp_path):
    form, dialogs = save_form
    dialogs.save.return_value = ""

    newcode.NewCode._save_discontinuous(form)

    dialogs.error.assert_not_called()
    dialogs.save.assert_called_once()
    assert not list(tmp_path.iterdir())
    form.application.finish_new_code.assert_not_called()


def test_unfinished_recording_site_prevents_saving(save_form, tmp_path):
    form, dialogs = save_form
    form.discontinuous.has_unfinished.return_value = True
    message = assert_invalid_submission(form, dialogs, tmp_path)
    assert "Record or clear" in message


def test_existing_html_requires_permission_before_either_file_is_written(save_form, tmp_path):
    form, dialogs = save_form
    report = tmp_path / "framework.html"
    report.write_text("Existing report", encoding="utf-8")
    newcode.NewCode._save_discontinuous(form)

    dialogs.overwrite.assert_called_once()
    assert "framework.html" in dialogs.overwrite.call_args.args[1]
    assert report.read_text(encoding="utf-8") == "Existing report"
    assert not (tmp_path / "framework.jod").exists()
    form.application.finish_new_code.assert_not_called()

    dialogs.overwrite.return_value = True
    newcode.NewCode._save_discontinuous(form)
    assert report.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    assert (tmp_path / "framework.jod").is_file()
    form.application.finish_new_code.assert_called_once_with()


def test_failed_jod_publish_restores_existing_report(save_form, tmp_path, monkeypatch):
    form, dialogs = save_form
    codebook = tmp_path / "framework.jod"
    report = codebook.with_suffix(".html")
    report.write_text("Existing report", encoding="utf-8")
    dialogs.overwrite.return_value = True

    def competing_save(_source, destination):
        assert destination == codebook
        destination.write_text("Another writer's codebook", encoding="utf-8")
        raise FileExistsError("The chosen name is now in use")

    monkeypatch.setattr(newcode, "publish_new_file", competing_save)
    newcode.NewCode._save_discontinuous(form)

    assert "now in use" in dialogs.error.call_args.args[1]
    assert report.read_text(encoding="utf-8") == "Existing report"
    assert codebook.read_text(encoding="utf-8") == "Another writer's codebook"
    assert set(tmp_path.iterdir()) == {codebook, report}
    form.application.finish_new_code.assert_not_called()


def test_saving_does_not_replace_a_report_that_changed_during_confirmation(save_form, tmp_path):
    form, dialogs = save_form
    report = tmp_path / "framework.html"
    report.write_text("Existing report", encoding="utf-8")

    def confirm(*_args, **_kwargs):
        report.write_text("Report updated by another process", encoding="utf-8")
        return True

    dialogs.overwrite.side_effect = confirm
    newcode.NewCode._save_discontinuous(form)

    assert "changed while you were saving" in dialogs.error.call_args.args[1]
    assert report.read_text(encoding="utf-8") == "Report updated by another process"
    assert set(tmp_path.iterdir()) == {report}
    form.application.finish_new_code.assert_not_called()


def test_project_text_remains_data_in_jod_html_and_filename(save_form, tmp_path):
    form, dialogs = save_form
    form.project_name.get.return_value = "../Study & observers"
    form.description_text.get.return_value = "<script>foreign content</script>"
    form.discontinuous.codes = {"<gaze>": ["<absent>", "present"]}
    form.discontinuous.sites = {"<Participant>": ["<gaze>"]}
    newcode.NewCode._save_discontinuous(form)

    dialog_filename = dialogs.save.call_args.kwargs["initialfile"]
    assert "/" not in dialog_filename and "\\" not in dialog_filename
    specs = json.loads((tmp_path / "framework.jod").read_text(encoding="utf-8"))
    assert specs["project"] == form.project_name.get.return_value
    assert specs["description"] == form.description_text.get.return_value
    assert specs["codes"] == form.discontinuous.codes
    assert specs["sites"] == form.discontinuous.sites
    report = (tmp_path / "framework.html").read_text(encoding="utf-8")
    assert "<script>" not in report
    assert "&lt;script&gt;foreign content&lt;/script&gt;" in report
    assert "&lt;gaze&gt;" in report and "&lt;absent&gt;" in report and "&lt;Participant&gt;" in report
