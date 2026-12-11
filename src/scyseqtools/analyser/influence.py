"""Directional influence probabilities for tracks within each recording."""

from numbers import Integral
from pathlib import Path
import tkinter
from tkinter import messagebox

import ttkbootstrap as ttk

from scyseqtools.analyser.output_files import analysis_filename
from scyseqtools.analyser.paired_tracks import PairedTrackTool
from scyseqtools.analyser.pairing import Track, track_sequence, validate_pair
from scyseqtools.analyser.recordings import recording_keys
from scyseqtools.analyser.reports import AnalysisResult
from scyseqtools.analyser.symbolix import influence_probability_matrix


TITLE = "Influence Probability"
OUTPUT_DIR = "influence_probability"
INVALID_LAG = "Lag (samples) must be a positive whole number."


def _parse_lag(value):
    try:
        lag = int(value)
    except ValueError:
        raise ValueError(INVALID_LAG) from None
    if lag < 1:
        raise ValueError(INVALID_LAG)
    return lag


def build_influence_result(files, data, source_site, source_code, target_site, target_code,
                           lag, *, metadata=None, source_dir=None):
    """Validate all recording pairs and report their matrices in loaded-file order."""
    if not files:
        raise ValueError("Load at least one recording to compute influence probability.")
    if not all((source_site, source_code, target_site, target_code)):
        raise ValueError("Choose a site and code for Source and Target.")
    if source_site == target_site:
        raise ValueError("Choose different sites for Source and Target.")
    if not isinstance(lag, Integral) or isinstance(lag, bool) or lag < 1:
        raise ValueError(INVALID_LAG)
    if metadata is None:
        metadata = {}

    pairs = []
    for filename in files:
        source_track = Track(filename, source_site, source_code)
        target_track = Track(filename, target_site, target_code)
        source = track_sequence(data, source_track)
        target = track_sequence(data, target_track)
        try:
            validate_pair(source_track, source, target_track, target, metadata)
        except ValueError as exc:
            raise ValueError(f"{filename}: {exc}") from exc
        if lag >= len(source):
            raise ValueError(
                f"{filename}: Lag (samples) must be shorter than the "
                f"{len(source)} paired observations."
            )
        pairs.append((filename, source, target))

    # The CDX loader checks each track's state labels and order across recordings.
    _, first_source, first_target = pairs[0]
    source_states = first_source.alphabet.svals
    target_states = first_target.alphabet.svals
    headers = [
        "Filename", "Source site", "Source code", "Target site", "Target code",
        "Lag (samples)", "Source state",
        *(f"Future target ({state})" for state in target_states),
    ]
    rows = []
    for filename, source, target in pairs:
        matrix = influence_probability_matrix(source, target, lag)
        for state, probabilities in zip(source_states, matrix, strict=True):
            rows.append([
                filename, source_site, source_code, target_site, target_code, lag,
                state, *probabilities,
            ])

    source = (source_site, source_code)
    target = (target_site, target_code)
    recordings = sorted(recording_keys(files, metadata, source_dir=source_dir))
    filename = analysis_filename(
        ("influence", *source, "to", *target, f"lag_{lag}_samples"),
        (recordings, source, target, int(lag)),
    )
    return AnalysisResult(TITLE, filename, headers, rows, [])


class InfluenceProbabilityTool(PairedTrackTool):
    """Select ordered tracks and a lag, then offer to export their matrices."""

    def __init__(self, parent):
        super().__init__(
            parent,
            title=TITLE,
            description="Estimate the probability of a future Target state given the current Source state.",
            compute_text="Compute influence probability",
            command=self.launch,
        )
        lag_control = ttk.Frame(self.select_frame)
        lag_control.grid(column=0, row=1, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(lag_control, text="Lag (samples)").pack(side="left", padx=(0, 6))
        self.lag_samples = tkinter.StringVar(master=self.tab, value="1")
        ttk.Entry(lag_control, textvariable=self.lag_samples, width=8).pack(side="left")
        self.lag_samples.trace_add("write", lambda *_: self._update_launch_state())
        self._update_launch_state()

    def _input_error(self):
        message = super()._input_error()
        if message:
            return message
        try:
            _parse_lag(self.lag_samples.get())
        except ValueError as exc:
            return str(exc)
        return ""

    def launch(self):
        """Calculate the selected influence probabilities and offer to save them."""
        try:
            result = build_influence_result(
                self.selected_files,
                self.gdata,
                self._selected_value(self.source_site),
                self._selected_value(self.source_code),
                self._selected_value(self.target_site),
                self._selected_value(self.target_code),
                _parse_lag(self.lag_samples.get()),
                metadata=self.metadata,
                source_dir=self.source_dir,
            )
        except (ArithmeticError, ValueError) as exc:
            messagebox.showerror("Could not compute influence probability", str(exc), parent=self.tab)
            return

        self.footer.set_result(result, Path(self.parent.cwd) / OUTPUT_DIR)
        self.footer.export()
