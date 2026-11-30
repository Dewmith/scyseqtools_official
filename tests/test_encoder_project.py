import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from scyseqtools.encoder.project import Project, Selection, check_writable, write_text
from scyseqtools.encoder.raters import ConfirmLegacyRater, prepare_rater_folder, reserve_rater


SESSION = Selection("P001", "S001", "R001")


def test_descriptor_round_trip_and_stale_editor(managed_project):
    root = managed_project.root
    stale = Project.load(root)
    updated = managed_project.save(dict(managed_project.spec, name="Changed"))
    assert updated.id == stale.id
    assert updated.participants == stale.participants
    with pytest.raises(ValueError, match="changed on disk"):
        stale.save(dict(stale.spec, name="Stale edit"))
    assert Project.load(root).spec["name"] == "Changed"


@pytest.mark.parametrize("folder", ["..", "Session/2", "Session\\2", "NUL"])
def test_descriptor_rejects_invalid_folder_names(managed_project, folder):
    invalid = dict(managed_project.spec, raters={"R001": folder})
    with pytest.raises(ValueError, match="Invalid folder name"):
        managed_project.save(invalid)


def test_paths_and_sequence_numbers(managed_project, tmp_path):
    project = managed_project
    media = project.root / "media" / "Participant 1" / "Session 1"
    media.mkdir(parents=True)
    assert project.browse("media", SESSION) == media
    assert project.browse("codebooks", SESSION) == project.root
    assert project.mapped_selection(project.path_folders(media / "example.mp4", "media")) == SESSION.session_only()
    assert not project.path_folders(media / "nested" / "example.mp4", "media")
    rater = project.directory("data", SESSION)
    rater.mkdir(parents=True)
    external = tmp_path / "share"
    external.mkdir()
    (rater / "P001_S001_R001_seq-002.cdx").write_text("{}")
    identity = project.sequence_identity(SESSION, 8)
    (external / "renamed.cdx").write_text(json.dumps({"project_context": identity}))
    (external / "P001_S001_R002_seq-099.cdx").write_text("{}")
    name, identity = project.next_sequence(SESSION, external)
    assert name == "P001_S001_R001_seq-009.cdx"
    assert identity == project.sequence_identity(SESSION, 9)
    with pytest.raises(ValueError, match="different participant, session, or rater"):
        project.check_data_location(rater.with_name("Rater 2") / "nested", SESSION)
    with pytest.raises(ValueError, match="read-only"):
        check_writable(media / "new.cdx")


def test_publication_cannot_replace_an_existing_file(tmp_path):
    path = tmp_path / "existing.cdx"
    write_text(path, "existing", replace=False)
    with pytest.raises(FileExistsError):
        write_text(path, "new", replace=False)
    assert path.read_text() == "existing"
    assert list(tmp_path.iterdir()) == [path]


def test_rater_lookup_across_sessions_and_session_maps(managed_project):
    project = managed_project
    first_session = SESSION.session_only()
    second_session = Selection("P001", "S002")
    project, alice = reserve_rater(project, first_session, "  Alice  ")
    assert alice.rater == "R003"
    first_folder = prepare_rater_folder(project, alice)
    assert first_folder.name == "Rater 3"
    project, sam = reserve_rater(project, first_session, "Sam")
    assert sam.rater == "R004"
    prepare_rater_folder(project, sam)
    project, returning = reserve_rater(project, second_session, "aLiCe")
    assert returning.rater == alice.rater
    second_folder = prepare_rater_folder(project, returning)

    assert json.loads((first_folder.parent / "rater-map.json").read_bytes())["raters"] == {
        "R003": {"folder": "Rater 3", "name": "Alice"},
        "R004": {"folder": "Rater 4", "name": "Sam"},
    }
    assert json.loads((second_folder.parent / "rater-map.json").read_bytes())["raters"] == {
        "R003": {"folder": "Rater 3", "name": "Alice"},
    }


def test_legacy_name_requires_folder_confirmation_across_registered_sessions(managed_project):
    project = managed_project
    session = SESSION.session_only()
    old_session = project.directory("data", Selection("P001", "S002"))
    for folder, names in (("Rater 07", ["Alice"]), ("Rater 8", ["Alice", "Sam"])):
        path = old_session / folder
        path.mkdir(parents=True)
        record = {"history": [["date", name, ""] for name in names]}
        if folder == "Rater 07":
            record["project_context"] = project.sequence_identity(Selection("P001", "S002", "R007"), 1)
        (path / "old.cdx").write_text(json.dumps(record))

    with pytest.raises(ConfirmLegacyRater) as error:
        reserve_rater(project, session, "Alice")
    candidates = {candidate.folder: candidate for candidate in error.value.candidates}
    assert set(candidates) == {"Rater 07", "Rater 8"}
    assert set(candidates["Rater 8"].names.values()) == {"Alice", "Sam"}
    assert not Project.load(project.root).rater_names

    project, assigned = reserve_rater(project, session, "Alice", candidates["Rater 07"])
    assert assigned.rater == "R007"
    assert prepare_rater_folder(project, assigned).name == "Rater 07"
    project, other = reserve_rater(project, session, "Noor")
    assert other.rater == "R009"


def test_simultaneous_rater_reservations_get_distinct_ids(managed_project, monkeypatch):
    barrier = Barrier(2)
    save = Project.save

    def simultaneous_save(self, spec):
        if self.revision == managed_project.revision:
            barrier.wait(timeout=8)
        return save(self, spec)

    monkeypatch.setattr(Project, "save", simultaneous_save)

    def reserve_and_prepare(name):
        project, selection = reserve_rater(managed_project, SESSION.session_only(), name)
        folder = prepare_rater_folder(project, selection)
        return selection.rater, folder

    with ThreadPoolExecutor(max_workers=2) as executor:
        assignments = list(executor.map(reserve_and_prepare, ("Alice", "Sam")))

    assert {rater for rater, _ in assignments} == {"R003", "R004"}
    project = Project.load(managed_project.root)
    assert set(project.rater_names.values()) == {"Alice", "Sam"}
    rater_map = json.loads((assignments[0][1].parent / "rater-map.json").read_bytes())
    assert {key: entry["name"] for key, entry in rater_map["raters"].items()} == project.rater_names
