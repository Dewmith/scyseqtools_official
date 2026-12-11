"""Explicit export results shared by analyser operations and the GUI writer."""

import csv
from dataclasses import dataclass
import io

from scyseq.sequence import Sequence


class _CsvBuffer(io.StringIO):
    def write(self, record):
        # The writer quotes both CR and LF with its default record terminator.
        return super().write(record.removesuffix("\r\n") + "\n")


def to_csv_lines(headers, rows):
    buffer = _CsvBuffer(newline="")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().splitlines(keepends=True)


@dataclass
class TableExport:
    """A CSV filename and serialized lines, including the header."""

    filename: str
    lines: list[str]


@dataclass
class SequenceExport:
    """One Codix file, with sequences indexed first by site, then by code."""

    filename: str
    sequences_by_site: dict[str, dict[str, Sequence]]


@dataclass
class SequenceExports:
    """Codix exports in source-file order, so source metadata stays aligned."""

    files: list[SequenceExport]
