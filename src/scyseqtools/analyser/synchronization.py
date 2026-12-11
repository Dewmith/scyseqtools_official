"""
Synchronization likelihood and direction support for the analyser GUI.
"""

import csv
import io
from pathlib import Path
import tkinter.messagebox

from scyseq.information import mutual_information
from scyseq.recurrence import mcr, synchronization_likelihood
from scyseqtools.analyser.output_files import analysis_filename
from scyseqtools.analyser.paired_tracks import PairedTrackTool, default_site_pair as default_site_pair
from scyseqtools.analyser.pairing import Track, track_sequence, validate_pair
from scyseqtools.analyser.recordings import recording_keys
from scyseqtools.analyser.reports import AnalysisResult


SEP = ";"
OUTPUT_DIR = "synchronization_likelihood_direction"


def build_synchronization_table(files, data, source, target, code, target_code=None,
                                *, metadata=None):
    """Compare two tracks per file, defaulting the target code to the source code."""
    source_code = code
    if target_code is None:
        target_code = source_code
    if metadata is None:
        metadata = {}
    if not files:
        raise ValueError("Load at least one file to compute synchronization.")
    if not source:
        raise ValueError("Select a source site.")
    if not target:
        raise ValueError("Select a target site.")
    if source == target:
        raise ValueError("Select different source and target sites.")
    if not source_code:
        raise ValueError("Select a source code.")
    if not target_code:
        raise ValueError("Select a target code.")

    headers = ["Filename", "Source site", "Source code", "Target site", "Target code",
               "SLH", "MI", "Dir"]
    rows = []

    for filename in files:
        source_track = Track(filename, source, source_code)
        target_track = Track(filename, target, target_code)
        source_seq = track_sequence(data, source_track)
        target_seq = track_sequence(data, target_track)
        try:
            validate_pair(source_track, source_seq, target_track, target_seq, metadata)
            if len(source_seq) < 2:
                raise ValueError("Synchronization needs at least two paired observations.")
            if source_code == target_code and source_seq.alphabet.svals != target_seq.alphabet.svals:
                raise ValueError("The same code must have matching state labels in the same order.")

            slh = synchronization_likelihood(source_seq, target_seq)
            mi = mutual_information(source_seq, target_seq)
            direction = mcr(source_seq, target_seq) - mcr(target_seq, source_seq)
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{filename}: {exc}") from exc

        rows.append([filename, source, source_code, target, target_code, slh, mi, direction])

    return headers, rows


def synchronization_filename(source, target, code, target_code=None, *,
                             files=(), metadata=None, source_dir=None):
    """Name the ordered tracks and recording batch."""
    source_track = (source, code)
    target_track = (target, code if target_code is None else target_code)
    recordings = sorted(recording_keys(files, metadata, source_dir=source_dir))
    return analysis_filename((*source_track, "to", *target_track, "synchronization"),
                             (recordings, source_track, target_track))


def to_csv_lines(headers, rows):
    """
    Convert a synchronization table into semicolon-separated CSV lines.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=SEP, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().splitlines(keepends=True)


class SynchronizationTool(PairedTrackTool):
    """
    Dedicated analyser tab for synchronization likelihood and direction.
    """

    def __init__(self, parent):
        super().__init__(
            parent,
            title="Synchronization",
            description="Compute synchronization likelihood, mutual information, "
                        "and direction for a source-target pair.",
            compute_text="Compute synchronization",
            command=self.launch,
        )
        self._update_launch_state()

    def launch(self):
        """
        Compute synchronization metrics and offer to export them.
        """
        source = self._selected_value(self.source_site)
        target = self._selected_value(self.target_site)
        source_code = self._selected_value(self.source_code)
        target_code = self._selected_value(self.target_code)

        try:
            headers, rows = build_synchronization_table(
                self.selected_files,
                self.gdata,
                source,
                target,
                source_code,
                target_code,
                metadata=self.metadata,
            )
        except Exception as exc:
            tkinter.messagebox.showerror(
                title="Could not compute synchronization",
                message=str(exc),
            )
            return

        filename = synchronization_filename(source, target, source_code, target_code,
                                            files=self.selected_files, metadata=self.metadata,
                                            source_dir=self.source_dir)
        result = AnalysisResult("Synchronization", filename, headers, rows, [])
        self.footer.set_result(result, Path(self.parent.cwd) / OUTPUT_DIR)
        self.footer.export()
