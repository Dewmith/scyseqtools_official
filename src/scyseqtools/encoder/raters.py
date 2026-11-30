"""Resolve rater identities and publish each session's rater map."""

from dataclasses import dataclass, field
import json
import re

from scyseqtools.encoder.project import (
    Project, ProjectChanged, Selection, check_writable, descriptor_lock, next_id,
    rater_name_key, read_cdx, valid_id, validate_folder, write_text,
)


RATER_MAP = "rater-map.json"
NUMBERED_FOLDER = re.compile(r"Rater\s*([0-9]+)", re.IGNORECASE)


@dataclass
class LegacyRater:
    folder: str
    locations: list = field(default_factory=list)
    names: dict = field(default_factory=dict)
    ids: set = field(default_factory=set)


class ConfirmLegacyRater(ValueError):
    def __init__(self, candidates):
        super().__init__("Choose the folder that belongs to this rater.")
        self.candidates = candidates


def recorded_rater_names(record):
    history = record.get("history")
    if not isinstance(history, list):
        return {}
    return {rater_name_key(entry[1]): entry[1].strip() for entry in history
            if isinstance(entry, (list, tuple)) and len(entry) >= 2
            and isinstance(entry[1], str) and entry[1].strip()}


def numbered_folder_id(folder):
    match = NUMBERED_FOLDER.fullmatch(folder)
    if match and int(match[1]) > 0:
        return f"R{int(match[1]):03d}"
    return ""


def legacy_raters(project, session):
    """Read only direct rater folders in registered project sessions."""
    folders = {}
    reserved = set(project.raters)
    sessions = [session.session_only()]
    sessions.extend(Selection(participant, session_id)
                    for participant in project.participants
                    for session_id in project.sessions(participant)
                    if (participant, session_id) != (session.participant, session.session))
    for selection in sessions:
        directory = project.directory("data", selection)
        if directory.resolve() != directory or not directory.is_dir():
            continue
        for folder in sorted(directory.iterdir(), key=lambda path: path.name.casefold()):
            numbered = numbered_folder_id(folder.name)
            if numbered:
                reserved.add(numbered)
            if not folder.is_dir() or folder.resolve() != folder:
                continue
            candidate = folders.setdefault(folder.name.casefold(), LegacyRater(folder.name))
            candidate.locations.append(folder.relative_to(project.root))
            for path in sorted(folder.iterdir(), key=lambda path: path.name.casefold()):
                if path.suffix.lower() != ".cdx" or not path.is_file() or path.resolve().parent != folder:
                    continue
                try:
                    record = read_cdx(path)
                except (FileNotFoundError, ValueError):
                    continue
                if not isinstance(record, dict):
                    continue
                identity = record.get("project_context")
                if isinstance(identity, dict):
                    if (identity.get("project_id") != project.id
                            or identity.get("participant_id") != selection.participant
                            or identity.get("session_id") != selection.session):
                        continue
                    rater_id = identity.get("rater_id")
                    if valid_id(rater_id, "R"):
                        candidate.ids.add(rater_id)
                        reserved.add(rater_id)
                names = recorded_rater_names(record)
                names.pop(rater_name_key(folder.name), None)  # Older versions prefilled the folder label.
                candidate.names.update(names)
    return folders, reserved


def choose_rater(project, selection, name, confirmed):
    key = rater_name_key(name)
    for rater_id, known_name in project.rater_names.items():
        if rater_name_key(known_name) == key:
            if selection.rater and selection.rater != rater_id:
                raise ValueError(f"{known_name} is already registered as {rater_id}.")
            return rater_id, project.raters[rater_id]
    if selection.rater in project.rater_names:
        raise ValueError(f"{selection.rater} is already assigned to {project.rater_names[selection.rater]}.")

    folders, reserved = legacy_raters(project, selection)
    selected_folder = project.raters.get(selection.rater, "")
    selected = folders.get(selected_folder.casefold())
    candidates = [folder for folder in folders.values() if key in folder.names]
    if selected and (selected.names or selected.ids - {selection.rater}) and selected not in candidates:
        candidates.insert(0, selected)
    if candidates:
        if confirmed not in candidates:
            raise ConfirmLegacyRater(candidates)
        folder = confirmed.folder
        registered = next((rater_id for rater_id, value in project.raters.items()
                           if value.casefold() == folder.casefold()), "")
        if len(confirmed.ids) > 1 and not registered:
            raise ValueError(f"{folder} contains several rater IDs. Register the correct folder and ID "
                             "in Project Details before using it.")
        rater_id = registered or next(iter(confirmed.ids), "")
        if rater_id in project.raters and not registered:
            raise ValueError(f"The sequences in {folder} refer to {rater_id}, which is assigned to "
                             f"{project.raters[rater_id]}. Check the folders in Project Details.")
        if rater_id in project.rater_names:
            raise ValueError(f"{folder} is already assigned to {project.rater_names[rater_id]}.")
        numbered = numbered_folder_id(folder)
        if not rater_id:
            rater_id = numbered if numbered and numbered not in project.raters else next_id(reserved, "R")
        return rater_id, project.raters.get(rater_id, folder)
    if selected_folder:
        return selection.rater, selected_folder
    rater_id = next_id(reserved, "R")
    return rater_id, f"Rater {int(rater_id[1:])}"


def reserve_rater(project, selection, name, confirmed=None):
    """Retry against fresh project data when another Encoder registers first."""
    name = name.strip()
    if not name:
        raise ValueError("Enter the rater's name.")
    for _ in range(4):
        current = Project.load(project.root)
        if (current.id != project.id or not current.has_session(selection)
                or current.directory("data", selection.session_only())
                != project.directory("data", selection.session_only())
                or current.raters.get(selection.rater) != project.raters.get(selection.rater)):
            raise ValueError("Project folders changed. Reopen the project before recording.")
        rater_id, folder = choose_rater(current, selection, name, confirmed)
        assignment = Selection(selection.participant, selection.session, rater_id)
        if rater_id in current.rater_names:
            return current, assignment
        spec = dict(current.spec, raters={**current.raters, rater_id: folder},
                    rater_names={**current.rater_names, rater_id: name})
        try:
            return current.save(spec), assignment
        except ProjectChanged:
            continue
    raise ValueError("Project details are changing. Try recording again.")


def prepare_rater_folder(project, selection):
    folder = project.directory("data", selection)
    path = folder.parent / RATER_MAP
    lock = path.with_suffix(".lock")
    check_writable(folder / "sequence.cdx", project.root)
    check_writable(path, project.root)
    check_writable(lock, project.root)
    if folder.resolve() != folder or path.resolve() != path or lock.resolve() != lock:
        raise ValueError("The rater folder or map points to a different location.")
    folder.mkdir(parents=True, exist_ok=True)

    with descriptor_lock(path):
        try:
            previous = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            previous = {"schema_version": 1, "raters": {}}
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ValueError(f"Cannot read {path.name}. {error}") from error
        if (not isinstance(previous, dict) or type(previous.get("schema_version")) is not int
                or previous["schema_version"] != 1 or not isinstance(previous.get("raters"), dict)):
            raise ValueError(f"{path.name} has an unsupported format.")
        raters = previous["raters"]
        for rater_id, entry in raters.items():
            if (not valid_id(rater_id, "R") or not isinstance(entry, dict)
                    or not isinstance(entry.get("name"), str) or not entry["name"].strip()):
                raise ValueError(f"{path.name} has an invalid rater mapping.")
            validate_folder(entry.get("folder"))
        entry = {"folder": project.raters[selection.rater], "name": project.rater_names[selection.rater]}
        updated = {**raters, selection.rater: entry}
        if updated != raters:
            write_text(path, json.dumps(dict(schema_version=1, raters=dict(sorted(updated.items()))),
                                        ensure_ascii=False, indent=2) + "\n")
    return folder
