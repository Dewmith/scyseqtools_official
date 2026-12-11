"""In-memory code and subject definitions for continuous coding."""

from dataclasses import dataclass
from types import MappingProxyType


BEHAVIOR_TYPES = {"state": "State", "event": "Point event"}


def project_errors(project_name, description):
    errors = []
    if not project_name.strip():
        errors.append("Enter the name of the project.")
    if not description.strip():
        errors.append("Enter the description of the project.")
    return errors


@dataclass(frozen=True)
class Behavior:
    name: str
    kind: str


class ContinuousDraft:
    def __init__(self):
        self._codes = {}
        self._subjects = {}

    @property
    def codes(self):
        return MappingProxyType(self._codes)

    @property
    def subjects(self):
        return MappingProxyType(self._subjects)

    def record_code(self, name, rows, *, original=None):
        name = _entry_name(name, self._codes, original, "code")
        behaviors = []
        seen = set()
        for index, (item, kind) in enumerate(rows, start=1):
            item = item.strip()
            if not item:
                raise ValueError(f"Enter a name for item {index}.")
            if item in seen:
                raise ValueError(f"Item name {item!r} is already used in this code.")
            if kind not in BEHAVIOR_TYPES:
                raise ValueError(f"Select State or Point event for item {index} ({item}).")
            seen.add(item)
            behaviors.append(Behavior(item, kind))
        if not behaviors:
            raise ValueError("Add at least one item to the code.")

        if original is not None and original != name:
            del self._codes[original]
            for subject, codes in self._subjects.items():
                if original in codes:
                    self._subjects[subject] = tuple(name if code == original else code for code in codes)
        self._codes[name] = tuple(behaviors)
        return name

    def validate_code_deletion(self, name):
        for subject, codes in self._subjects.items():
            if name in codes:
                raise ValueError(
                    f"{name!r} is assigned to {subject!r}. "
                    "Remove it from every subject assignment before deleting the code."
                )

    def delete_code(self, name):
        self.validate_code_deletion(name)
        del self._codes[name]

    def record_subject(self, name, codes, *, original=None):
        name = _entry_name(name, self._subjects, original, "subject")
        codes = tuple(dict.fromkeys(codes))
        if not codes:
            raise ValueError("Select at least one code for the subject.")
        for code in codes:
            if code not in self._codes:
                raise ValueError(f"Code {code!r} is unavailable. Select a code from Available codes.")
        if original is not None and original != name:
            del self._subjects[original]
        self._subjects[name] = codes
        return name

    def delete_subject(self, name):
        del self._subjects[name]

    def prepare_codebook(self, project_name, description, selection, *, project_id=None):
        """Return a detached snapshot of a complete draft for later persistence."""
        errors = project_errors(project_name, description)
        if not self._codes:
            errors.append("Record at least one code.")
        if not self._subjects:
            errors.append("Add at least one subject.")
        if errors:
            raise ValueError("\n".join(errors))
        return {
            "project": project_name.strip(),
            "description": description.strip(),
            "project_context": {
                "project_id": project_id,
                "participant_id": selection.participant,
                "session_id": selection.session,
            },
            "codes": {code: [item.name for item in items] for code, items in self._codes.items()},
            "item_types": {
                code: {item.name: item.kind for item in items} for code, items in self._codes.items()
            },
            "sites": {subject: list(codes) for subject, codes in self._subjects.items()},
        }


def _entry_name(name, entries, original, label):
    name = name.strip()
    if not name:
        raise ValueError(f"Enter a {label} name.")
    if original is not None and original not in entries:
        raise ValueError(f"The {label} being edited is no longer available.")
    if name != original and name in entries:
        raise ValueError(f"{label.capitalize()} name {name!r} already exists.")
    return name
