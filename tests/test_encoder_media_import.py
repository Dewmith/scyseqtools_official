from threading import Event
from unittest.mock import Mock

import pytest

from scyseqtools.encoder import media_import
from scyseqtools.encoder.project import Selection


SESSION = Selection("P001", "S001", "R001")


def import_options():
    return dict(cancelled=Event(), confirm_name=Mock(return_value=True), progress=Mock())


def test_import_creates_shared_session_folders_and_reuses_identical_file(managed_project, tmp_path):
    source = tmp_path / "recording.mp4"
    source.write_bytes(b"original recording")
    folder = managed_project.directory("media", SESSION)
    options = import_options()

    imported = media_import.import_media(managed_project, SESSION, source, **options)
    assert imported == folder / source.name
    assert imported.read_bytes() == source.read_bytes() == b"original recording"
    options["progress"].assert_called_with(len(b"original recording"), len(b"original recording"))

    second_rater = Selection(SESSION.participant, SESSION.session, "R002")
    options["progress"].reset_mock()
    assert media_import.import_media(managed_project, second_rater, source, **options) == imported
    options["progress"].assert_not_called()
    options["confirm_name"].assert_not_called()
    assert list(folder.iterdir()) == [imported]


def test_conflicting_name_requires_confirmation_and_keeps_both(managed_project, tmp_path):
    source = tmp_path / "recording.mp4"
    source.write_bytes(b"incoming")
    folder = managed_project.directory("media", SESSION)
    folder.mkdir(parents=True)
    existing = folder / source.name
    existing.write_bytes(b"original")
    numbered = folder / "recording-2.mp4"
    options = import_options()

    options["confirm_name"].return_value = False
    with pytest.raises(media_import.MediaImportCancelled):
        media_import.import_media(managed_project, SESSION, source, **options)
    options["confirm_name"].assert_called_once_with(numbered)
    assert list(folder.iterdir()) == [existing]

    options["confirm_name"].return_value = True
    options["confirm_name"].reset_mock()
    assert media_import.import_media(managed_project, SESSION, source, **options) == numbered
    options["confirm_name"].assert_called_once_with(numbered)
    assert existing.read_bytes() == b"original"
    assert numbered.read_bytes() == source.read_bytes() == b"incoming"

    options["confirm_name"].reset_mock()
    assert media_import.import_media(managed_project, SESSION, source, **options) == numbered
    options["confirm_name"].assert_not_called()


@pytest.mark.parametrize("same_contents", [False, True])
def test_import_rechecks_name_claimed_by_another_encoder(managed_project, tmp_path, monkeypatch, same_contents):
    source = tmp_path / "recording.mp4"
    source.write_bytes(b"incoming")
    folder = managed_project.directory("media", SESSION)
    existing = folder / source.name
    other_copy = b"incoming" if same_contents else b"different"
    publish = media_import.publish_new_file

    def publish_with_conflict(staged, path, **kwargs):
        if path == existing:
            path.write_bytes(other_copy)
        publish(staged, path, **kwargs)

    monkeypatch.setattr(media_import, "publish_new_file", publish_with_conflict)
    options = import_options()
    result = media_import.import_media(managed_project, SESSION, source, **options)

    assert existing.read_bytes() == other_copy
    assert result.read_bytes() == source.read_bytes()
    if same_contents:
        assert result == existing
        options["confirm_name"].assert_not_called()
    else:
        assert result == folder / "recording-2.mp4"
        options["confirm_name"].assert_called_once_with(result)
    assert set(folder.iterdir()) == {existing, result}


@pytest.mark.parametrize("cancel_copy", [False, True], ids=["write-error", "cancel"])
def test_import_removes_partial_copy_on_error_or_cancel(managed_project, tmp_path, monkeypatch, cancel_copy):
    source = tmp_path / "recording.mp4"
    source.write_bytes(b"incoming")
    folder = managed_project.directory("media", SESSION)
    folder.mkdir(parents=True)
    other = folder / "other.mp4"
    other.write_bytes(b"keep")
    options = import_options()

    if cancel_copy:
        def cancel_after_write(copied, total):
            if copied:
                options["cancelled"].set()

        options["progress"] = cancel_after_write
        error = media_import.MediaImportCancelled
    else:
        monkeypatch.setattr(media_import, "publish_new_file", Mock(side_effect=PermissionError("Access denied")))
        error = PermissionError
    with pytest.raises(error):
        media_import.import_media(managed_project, SESSION, source, **options)
    assert list(folder.iterdir()) == [other]
    assert other.read_bytes() == b"keep"
    assert source.read_bytes() == b"incoming"
