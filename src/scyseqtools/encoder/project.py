"""On-disk project metadata and Encoder file placement."""

from contextlib import contextmanager
from dataclasses import dataclass
import errno
import json
import os
from pathlib import Path, PureWindowsPath
import re
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from time import sleep
from uuid import UUID, uuid4


DESCRIPTOR = "project-desc.json"
CDX_FILETYPES = [("ScySeqTools data file", "*.cdx")]
JOD_FILETYPES = [("Code definition", "*.jod")]
SEQUENCE_NAME = re.compile(r"(P[0-9]{3,})_(S[0-9]{3,})_(R[0-9]{3,})_seq-([0-9]{3,})\.cdx",
                           re.IGNORECASE)


def read_cdx(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        return json.loads(path.read_text())


def write_text(path, text, *, replace=True):
    """Stage a whole file and publish it, optionally with an exclusive name."""
    pending = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                delete=False) as stream:
            pending = Path(stream.name)
            stream.write(text)
        if replace:
            pending.replace(path)
        else:
            publish_new_file(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def publish_new_file(staged, path, *, copy_stream=copyfileobj):
    """Publish a staged file without overwriting an existing destination."""
    if os.name == "nt":
        staged.rename(path)  # Windows rename fails if the destination exists.
        return
    try:
        os.link(staged, path)
    except OSError as error:
        if error.errno not in (errno.EOPNOTSUPP, errno.EPERM, errno.ENOSYS, errno.EMLINK):
            raise
        with staged.open("rb") as source:
            output = path.open("xb")
            try:
                with output:
                    copy_stream(source, output)
            except BaseException:
                path.unlink(missing_ok=True)
                raise


@contextmanager
def descriptor_lock(path):
    """Serialize metadata updates across Encoder instances."""
    with path.with_suffix(".lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt

            def acquire():
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for attempt in range(20):
            try:
                acquire()
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN) or attempt == 19:
                    raise
                sleep(0.025)
        yield


def valid_id(value, prefix):
    return (isinstance(value, str) and re.fullmatch(prefix + r"[0-9]{3,}", value)
            and int(value[1:]) > 0 and value == f"{prefix}{int(value[1:]):03d}")


def next_id(entries, prefix):
    return f"{prefix}{max((int(key[1:]) for key in entries), default=0) + 1:03d}"


def validate_folder(value):
    if (not isinstance(value, str) or not value or value in (".", "..")
            or value != value.strip() or value.endswith(".") or PureWindowsPath(value).is_reserved()
            or any(char in '<>:"/\\|?*' or ord(char) < 32 for char in value)):
        raise ValueError(f"Invalid folder name {value!r}. Enter a single folder name.")


def validate_folders(entries, prefix):
    if not isinstance(entries, dict):
        raise ValueError("Folder mappings must be JSON objects.")
    seen = set()
    for key, folder in entries.items():
        if not valid_id(key, prefix):
            raise ValueError(f"Invalid folder ID {key!r}.")
        validate_folder(folder)
        if folder.casefold() in seen:
            raise ValueError(f"Folder {folder!r} is mapped more than once in the same group.")
        seen.add(folder.casefold())


def validate_descriptor(spec):
    if (not isinstance(spec, dict) or type(spec.get("schema_version")) is not int
            or spec["schema_version"] != 1):
        raise ValueError("Expected project descriptor version 1.")
    try:
        if str(UUID(spec["project_id"])) != spec["project_id"]:
            raise ValueError
    except (KeyError, ValueError, AttributeError, TypeError):
        raise ValueError("The project ID must be a UUID.") from None
    if not isinstance(spec.get("name"), str) or not spec["name"].strip():
        raise ValueError("Enter a project name.")
    if not isinstance(spec.get("description", ""), str):
        raise ValueError("The project description must be text.")
    participants = spec.get("participants")
    if not isinstance(participants, dict):
        raise ValueError("Participant mappings must be a JSON object.")
    for participant in participants.values():
        if not isinstance(participant, dict):
            raise ValueError("Each participant needs a folder and a sessions object.")
        validate_folders(participant.get("sessions"), "S")
    validate_folders({key: value.get("folder") for key, value in participants.items()}, "P")
    validate_folders(spec.get("raters"), "R")
    names = spec.get("rater_names", {})
    if not isinstance(names, dict) or names.keys() - spec["raters"].keys():
        raise ValueError("Rater names must be keyed by registered rater IDs.")
    if any(not isinstance(name, str) or not name.strip() for name in names.values()):
        raise ValueError("Each registered rater name must contain text.")
    if len({rater_name_key(name) for name in names.values()}) != len(names):
        raise ValueError("A rater name can only be assigned to one rater ID.")


def rater_name_key(name):
    return name.strip().casefold()


class ProjectChanged(ValueError):
    """A project descriptor was edited after it was loaded."""


@dataclass(frozen=True)
class Selection:
    participant: str = ""
    session: str = ""
    rater: str = ""

    def session_only(self):
        return Selection(self.participant, self.session)


@dataclass(frozen=True)
class Project:
    root: Path
    spec: dict
    revision: bytes = None

    @classmethod
    def new(cls, root):
        return cls(root, dict(schema_version=1, project_id=str(uuid4()), name=root.name,
                              participants={}, raters={}))

    @classmethod
    def load(cls, root):
        revision = (root / DESCRIPTOR).read_bytes()
        spec = json.loads(revision.decode("utf-8-sig"))
        validate_descriptor(spec)
        return cls(root, spec, revision)

    @property
    def id(self):
        return self.spec["project_id"]

    @property
    def participants(self):
        return self.spec["participants"]

    @property
    def raters(self):
        return self.spec["raters"]

    @property
    def rater_names(self):
        return self.spec.get("rater_names", {})

    def sessions(self, participant):
        return self.participants.get(participant, {}).get("sessions", {})

    def save(self, spec):
        validate_descriptor(spec)
        path = self.root / DESCRIPTOR
        check_writable(path, self.root)
        check_writable(path.with_suffix(".lock"), self.root)
        with descriptor_lock(path):
            try:
                current = path.read_bytes()
            except FileNotFoundError:
                current = None
            if current != self.revision:
                raise ProjectChanged("Project details changed on disk. Reopen the project and retry.")
            write_text(path, json.dumps(spec, ensure_ascii=False, indent=2) + "\n",
                       replace=current is not None)
            return self.load(self.root)

    def directory(self, kind, selection=Selection()):
        path = self.root / kind
        session = self.sessions(selection.participant).get(selection.session)
        if session:
            path /= self.participants[selection.participant]["folder"]
            path /= session
            if kind == "data" and selection.rater in self.raters:
                path /= self.raters[selection.rater]
        return path

    def browse(self, kind, selection=Selection()):
        path = self.directory(kind, selection)
        while path != self.root:
            try:
                if path.is_dir() and (kind == "media" or path.resolve() == path):
                    return path
            except (OSError, RuntimeError):
                pass
            path = path.parent
        return self.root

    def path_folders(self, file, kind):
        """Read an exact layout path whose resolved location stays in the same tree."""
        tree = self.root / kind
        try:
            parts = file.absolute().relative_to(tree).parts
            depth = 4 if kind == "data" else 3
            if len(parts) == depth and file.resolve().parent == file.absolute().parent:
                return parts[:-1]
        except (ValueError, OSError, RuntimeError):
            pass
        return ()

    def mapped_selection(self, folders):
        if not folders:
            return Selection()
        participant = folder_id({key: value["folder"] for key, value in self.participants.items()},
                                folders[0])
        return Selection(participant, folder_id(self.sessions(participant), folders[1]),
                         folder_id(self.raters, folders[2]) if len(folders) == 3 else "")

    def complete(self, selection):
        return self.has_session(selection) and selection.rater in self.raters

    def has_session(self, selection):
        return selection.session in self.sessions(selection.participant)

    def stored_selection(self, identity):
        if (not isinstance(identity, dict) or identity.get("project_id") != self.id
                or type(identity.get("sequence_number")) is not int or identity["sequence_number"] < 1
                or not all(isinstance(identity.get(key), str)
                           for key in ("participant_id", "session_id", "rater_id"))):
            raise ValueError("The sequence's stored identity does not match this project.")
        selection = Selection(identity["participant_id"], identity["session_id"], identity["rater_id"])
        if not self.complete(selection):
            raise ValueError("The stored participant, session, or rater ID is missing from this project.")
        return selection

    def check_data_location(self, parent, selection):
        tree = self.root / "data"
        for candidate in {parent.absolute(), parent.resolve()}:
            if not candidate.is_relative_to(tree):
                continue
            folders = candidate.relative_to(tree).parts
            if len(folders) < 2:
                continue
            mapped = self.mapped_selection(folders[:3])
            if ((mapped.participant and mapped.participant != selection.participant)
                    or (mapped.session and mapped.session != selection.session)
                    or (mapped.rater and mapped.rater != selection.rater)):
                raise ValueError("This folder maps to a different participant, session, or rater.")

    def sequence_identity(self, selection, number):
        return dict(project_id=self.id, participant_id=selection.participant,
                    session_id=selection.session, rater_id=selection.rater, sequence_number=number)

    def next_sequence(self, selection, destination, *, after=0):
        number = after
        prefix = (selection.participant, selection.session, selection.rater)
        destination = destination.resolve()
        for folder in {self.directory("data", selection), destination}:
            try:
                paths = list(folder.iterdir())
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError:
                if folder == destination:
                    raise
                continue
            for path in paths:
                if path.suffix.lower() != ".cdx" or not path.is_file():
                    continue
                match = SEQUENCE_NAME.fullmatch(path.name)
                if match and tuple(code.upper() for code in match.groups()[:3]) == prefix:
                    number = max(number, int(match[4]))
                try:
                    record = read_cdx(path)
                    identity = record.get("project_context") if isinstance(record, dict) else None
                    if self.stored_selection(identity) == selection:
                        number = max(number, identity["sequence_number"])
                except (ValueError, OSError):
                    continue
        number += 1
        return f"{'_'.join(prefix)}_seq-{number:03d}.cdx", self.sequence_identity(selection, number)


def folder_id(mappings, name):
    return next((key for key, folder in mappings.items() if Path(folder) == Path(name)), "")


def check_writable(path, project_root=None):
    """Protect media in the active project and in any project containing the destination."""
    absolute = path.absolute()
    resolved = path.resolve()
    message = "Project media is read-only. Choose a location outside the media folder."
    if project_root is not None:
        media = project_root / "media"
        if absolute.is_relative_to(media) or resolved.is_relative_to(media.resolve()):
            raise ValueError(message)
    for candidate in {absolute, resolved}:
        for folder in candidate.parents:
            if Path(folder.name) == Path("media") and (folder.parent / DESCRIPTOR).is_file():
                raise ValueError(message)
