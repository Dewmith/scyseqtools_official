import pytest

from scyseqtools.encoder.codebookdraft import Behavior, ContinuousDraft
from scyseqtools.encoder.project import Selection


@pytest.mark.parametrize(
    "name, rows, message",
    [
        ("  ", [("Still", "state")], "Enter a code name"),
        ("Movement", [], "Add at least one item"),
        ("Movement", [(" \t", "state")], "Enter a name for item 1"),
        ("Movement", [("Still", "")], "Select State or Point event"),
        ("Movement", [("Still", "unsupported")], "Select State or Point event"),
        ("Movement", [("Still", "state"), (" Still ", "event")], "already used"),
    ],
)
def test_invalid_behavior_definition_leaves_draft_unchanged(name, rows, message):
    draft = ContinuousDraft()
    draft.record_code("Other", [("Valid", "event")])

    with pytest.raises(ValueError, match=message):
        draft.record_code(name, rows)

    assert dict(draft.codes) == {"Other": (Behavior("Valid", "event"),)}
    assert not draft.subjects


def test_prepared_codebook_keeps_mixed_types_and_exact_clean_names():
    draft = ContinuousDraft()
    movement = draft.record_code(" Movement ", [(" Still ", "state"), ("Jump (high), turn!", "event")])
    draft.record_code("Posture", [("Sitting", "state")])
    subject = draft.record_subject(" Child ", [movement, "Posture"])
    draft.record_subject("Mother", [movement])
    selection = Selection("P001", "S002")
    snapshot = draft.prepare_codebook(" Study ", " Play observation ", selection, project_id="project-id")

    assert (movement, subject) == ("Movement", "Child")
    assert snapshot == {
        "project": "Study",
        "description": "Play observation",
        "project_context": {"project_id": "project-id", "participant_id": "P001", "session_id": "S002"},
        "codes": {"Movement": ["Still", "Jump (high), turn!"], "Posture": ["Sitting"]},
        "item_types": {"Movement": {"Still": "state", "Jump (high), turn!": "event"},
                       "Posture": {"Sitting": "state"}},
        "sites": {"Child": ["Movement", "Posture"], "Mother": ["Movement"]},
    }
    snapshot["codes"]["Movement"].clear()
    snapshot["item_types"]["Movement"].clear()
    snapshot["sites"]["Child"].clear()
    assert len(draft.codes["Movement"]) == 2
    assert draft.subjects["Child"] == ("Movement", "Posture")


@pytest.mark.parametrize(
    "subject, codes, message",
    [
        ("  ", ["Movement"], "Enter a subject name"),
        ("Mother", [], "Select at least one code"),
        ("Mother", ["Movement", "Missing"], "Code 'Missing' is unavailable"),
        (" Child ", ["Movement"], "already exists"),
    ],
)
def test_invalid_subject_definition_preserves_existing_assignments(subject, codes, message):
    draft = ContinuousDraft()
    draft.record_code("Movement", [("Jump", "event")])
    draft.record_subject("Child", ["Movement"])

    with pytest.raises(ValueError, match=message):
        draft.record_subject(subject, codes)

    assert dict(draft.subjects) == {"Child": ("Movement",)}


def test_failed_code_or_subject_edit_preserves_original_data():
    draft = ContinuousDraft()
    draft.record_code("Movement", [("Jump", "event")])
    draft.record_code("Posture", [("Sitting", "state")])
    draft.record_subject("Child", ["Movement"])
    draft.record_subject("Mother", ["Posture"])

    with pytest.raises(ValueError, match="already exists"):
        draft.record_code(" Posture ", [("Jump", "event")])
    with pytest.raises(ValueError, match="already exists"):
        draft.record_code("Posture", [("Jump", "event")], original="Movement")
    with pytest.raises(ValueError, match="Select State or Point event"):
        draft.record_code("Activity", [("Jump", "")], original="Movement")
    with pytest.raises(ValueError, match="unavailable"):
        draft.record_subject("Mother", ["Missing"], original="Mother")
    with pytest.raises(ValueError, match="already exists"):
        draft.record_subject("Mother", ["Movement"], original="Child")

    assert dict(draft.codes) == {
        "Movement": (Behavior("Jump", "event"),),
        "Posture": (Behavior("Sitting", "state"),),
    }
    assert dict(draft.subjects) == {"Child": ("Movement",), "Mother": ("Posture",)}


def test_editing_and_deleting_definitions_preserves_subject_relationships():
    draft = ContinuousDraft()
    draft.record_code("Movement", [("Jump", "event")])
    draft.record_code("Posture", [("Sitting", "state")])
    draft.record_subject("Child", ["Movement", "Posture"])
    draft.record_subject("Mother", ["Movement"])

    draft.record_code("Activity", [("Jump", "event"), ("Still", "state")], original="Movement")
    assert dict(draft.subjects) == {"Child": ("Activity", "Posture"), "Mother": ("Activity",)}
    with pytest.raises(ValueError, match="assigned to 'Child'"):
        draft.delete_code("Activity")
    draft.record_subject("Participant 1", ["Posture"], original="Child")
    with pytest.raises(ValueError, match="assigned to 'Mother'"):
        draft.delete_code("Activity")

    draft.delete_subject("Mother")
    assert draft.codes["Activity"] == (Behavior("Jump", "event"), Behavior("Still", "state"))
    draft.delete_code("Activity")
    assert dict(draft.subjects) == {"Participant 1": ("Posture",)}
    assert dict(draft.codes) == {"Posture": (Behavior("Sitting", "state"),)}


def test_incomplete_codebook_reports_required_fields_together():
    draft = ContinuousDraft()

    with pytest.raises(ValueError) as error:
        draft.prepare_codebook("", " ", Selection())

    assert str(error.value).splitlines() == [
        "Enter the name of the project.",
        "Enter the description of the project.",
        "Record at least one code.",
        "Add at least one subject.",
    ]
