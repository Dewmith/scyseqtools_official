"""Recording identity shared by Analyser exports."""

from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class RecordingIdentity:
    source_file: str
    participant: str
    session: str
    rater: str
    take: int | None
    project_id: str
    source_directory: str

    @property
    def key(self):
        return (self.project_id, self.source_directory, self.source_file,
                self.participant, self.session, self.rater, str(self.take or ""))

    @property
    def filename_parts(self):
        take = f"seq-{self.take:03d}" if self.take is not None else ""
        parts = tuple(filter(None, (self.participant, self.session, self.rater, take)))
        if len(parts) == 4:
            return parts
        path = Path(self.source_file)
        folders = (path.parent.as_posix(),) if path.parent != Path(".") else ()
        return (*parts, *folders, path.stem)


def recording_identity(filename, metadata=None, *, source_dir=None):
    """Read the Encoder identity and retain the CDX path as a source reference."""
    context = metadata.get("project_context") if isinstance(metadata, Mapping) else None
    if not isinstance(context, Mapping):
        context = {}
    project_id, participant, session, rater = (
        value if isinstance(value, str) and value.strip() else ""
        for value in (context.get(key) for key in (
            "project_id", "participant_id", "session_id", "rater_id"))
    )
    take = context.get("sequence_number")
    if type(take) is not int or take < 1:
        take = None
    directory = Path(os.path.abspath(source_dir)).as_posix() if source_dir and not project_id else ""
    return RecordingIdentity(Path(filename).as_posix(), participant, session, rater, take,
                             project_id, directory)


def recording_keys(files, metadata=None, *, source_dir=None):
    """Collect file identities in the caller's recording order."""
    metadata = metadata or {}
    return [recording_identity(name, metadata.get(name), source_dir=source_dir).key
            for name in files]
