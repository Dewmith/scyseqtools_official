"""Copy new recordings into a mapped Encoder session."""

import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

from scyseqtools.encoder.project import publish_new_file


BLOCK_SIZE = 1024 * 1024


class MediaImportCancelled(Exception):
    """The user cancelled the copy or declined a new filename."""


def _check_cancelled(cancelled):
    if cancelled.is_set():
        raise MediaImportCancelled


def _same_contents(source, candidate, cancelled):
    source.seek(0)
    with candidate.open("rb") as existing:
        while True:
            _check_cancelled(cancelled)
            block = source.read(BLOCK_SIZE)
            if block != existing.read(BLOCK_SIZE):
                return False
            if not block:
                return True


def _destination(source, filename, size, folder, cancelled):
    """Check the original and previously numbered names for an identical copy."""
    numbered_name = re.compile(
        rf"{re.escape(filename.stem)}-([1-9][0-9]*){re.escape(filename.suffix)}",
        re.IGNORECASE if os.name == "nt" else 0,
    )
    candidates = {1: folder / filename.name}
    try:
        for path in folder.iterdir():
            _check_cancelled(cancelled)
            match = numbered_name.fullmatch(path.name)
            if match and int(match[1]) >= 2:
                candidates[int(match[1])] = path
    except FileNotFoundError:
        pass

    occupied = set()
    for number, path in sorted(candidates.items()):
        _check_cancelled(cancelled)
        try:
            details = path.lstat()
            if stat.S_ISREG(details.st_mode) and details.st_size == size:
                if _same_contents(source, path, cancelled):
                    return path, True
            occupied.add(number)
        except FileNotFoundError:
            continue

    if 1 not in occupied:
        return candidates[1], False
    number = 2
    while number in occupied:
        number += 1
    return folder / f"{filename.stem}-{number}{filename.suffix}", False


def _check_folder(project, folder):
    if not project.root.is_dir():
        raise ValueError("The open project folder is unavailable.")
    if folder.resolve() != folder:
        raise ValueError("The session media folder points to a different location.")


def import_media(project, selection, filename, *, cancelled, confirm_name, progress):
    """Return a complete project copy, or raise and leave existing media intact."""
    if not project.has_session(selection):
        raise ValueError("Select a project participant and session before copying media.")
    folder = project.directory("media", selection).absolute()
    _check_folder(project, folder)
    filename = Path(filename)
    if not filename.is_file():
        raise ValueError("The selected recording is no longer available.")

    def copy_stream(source, destination):
        total = os.fstat(source.fileno()).st_size
        written = 0
        progress(written, total)
        while True:
            _check_cancelled(cancelled)
            block = source.read(BLOCK_SIZE)
            if not block:
                return
            destination.write(block)
            written += len(block)
            progress(written, total)

    staged = None
    try:
        with filename.open("rb") as source:
            initial = os.fstat(source.fileno())
            while True:
                _check_cancelled(cancelled)
                _check_folder(project, folder)
                path, identical = _destination(source, filename, initial.st_size, folder, cancelled)
                _check_cancelled(cancelled)
                if identical:
                    return path
                if path.name != filename.name and not confirm_name(path):
                    raise MediaImportCancelled
                _check_cancelled(cancelled)
                if staged is None:
                    _check_folder(project, folder)
                    folder.mkdir(parents=True, exist_ok=True)
                    _check_folder(project, folder)
                    with NamedTemporaryFile(dir=folder, prefix=".scyseq-media-",
                                            suffix=".part", delete=False) as output:
                        staged = Path(output.name)
                        source.seek(0)
                        copy_stream(source, output)
                    current = os.fstat(source.fileno())
                    if (current.st_size, current.st_mtime_ns) != (initial.st_size, initial.st_mtime_ns):
                        raise ValueError("The recording changed during copying. Try again once it is ready.")
                _check_cancelled(cancelled)
                _check_folder(project, folder)
                try:
                    publish_new_file(staged, path, copy_stream=copy_stream)
                except FileExistsError:
                    continue  # Recheck the new file before choosing another name.
                return path
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
