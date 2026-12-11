"""Label frequencies and batch exports for the selected recording tracks."""

from pathlib import Path
from tkinter import messagebox

import Pmw
import ttkbootstrap as ttk

from scyseqtools.analyser.exports import TableExport, to_csv_lines
from scyseqtools.analyser.kappa import common_codes_by_site
from scyseqtools.analyser.output_files import analysis_filename
from scyseqtools.analyser.pairing import Track, track_sequence
from scyseqtools.analyser.recordings import recording_identity
from scyseqtools.analyser.reports import AnalysisResult
from scyseqtools.analyser.resultpanel import ResultPanel, scrollable_page
from scyseqtools.analyser.symbolix import frequency_detail, sequence_statistics


IDENTITY_HEADERS = ("Source file", "Participant", "Session", "Rater", "Take",
                    "Site", "Code", "Observation count")


def build_statistics_result(files, data, site_codes, *, metadata=None, source_dir=None):
    """Capture the preview and both CSV layouts from the same frequency values."""
    if not files:
        raise ValueError("Load at least one recording to compute statistics.")
    site_codes = tuple(dict.fromkeys(site_codes))
    if not site_codes:
        raise ValueError("Select at least one site and code track.")

    metadata = metadata or {}
    recordings = {name: recording_identity(name, metadata.get(name), source_dir=source_dir)
                  for name in files}
    alphabets = {}
    rows, details, combined, individual = [], [], [], []
    for name, recording in recordings.items():
        for site, code in site_codes:
            sequence = track_sequence(data, Track(name, site, code))
            labels, count, values = sequence_statistics(sequence)
            if labels != alphabets.setdefault((site, code), labels):
                raise ValueError(f"{name}, {site}/{code}: label names and order must match across files.")
            identity_row = [recording.source_file, recording.participant, recording.session,
                            recording.rater, recording.take or "", site, code, count]
            frequencies = list(zip(labels, values, strict=True))
            combined.extend([*identity_row, label, value] for label, value in frequencies)
            rows.append([*identity_row, " · ".join(f"{label} = {value}" for label, value in frequencies)])
            details.append([frequency_detail(recording.source_file, site, code, count, labels, values)])

            filename = analysis_filename((*recording.filename_parts, site, code, "statistics"),
                                         (recording.key, site, code))
            headers = [*IDENTITY_HEADERS, *(f"Frequency ({label})" for label in labels)]
            individual.append(TableExport(filename, to_csv_lines(headers, [[*identity_row, *values]])))

    filename = analysis_filename(("statistics", "combined"),
                                 (sorted(recording.key for recording in recordings.values()),
                                  sorted(site_codes)))
    return AnalysisResult("Statistics", filename, [*IDENTITY_HEADERS, "Frequencies"], rows, details,
                          csv_data=([*IDENTITY_HEADERS, "State", "Frequency"], combined),
                          additional_tables=tuple(individual))


class StatisticsTool:
    def __init__(self, parent):
        self.parent = parent
        self.files = []
        self.data = {}
        self.metadata = {}
        self.source_dir = None
        self.site_codes = []
        self.tab = parent.notebook.add("Statistics")
        body = scrollable_page(self.tab)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        controls = ttk.Frame(body, padding=5)
        controls.grid(row=0, column=0, sticky="w")
        self.tracks = Pmw.ScrolledListBox(
            controls, labelpos="nw", label_text="Site → Code", items=[],
            listbox_width=42, listbox_height=4, listbox_selectmode="multiple",
            listbox_exportselection=False,
        )
        self.tracks.grid(row=0, column=0, rowspan=2, sticky="w")
        self.tracks.component("listbox").bind("<<ListboxSelect>>", self._update_launch_state)
        self.launch_button = ttk.Button(controls, text="Compute statistics", command=self.launch,
                                        bootstyle="primary")
        self.launch_button.grid(row=0, column=1, padx=8, sticky="sw")
        self.status = ttk.Label(controls, wraplength=250)
        self.status.grid(row=1, column=1, padx=8, sticky="nw")
        self._update_launch_state()
        self.panel = ResultPanel(body)
        self.panel.grid(row=1, column=0, sticky="nsew")
        self.panel.grid_remove()

    def update_state(self, state):
        selected = set(self._selected_tracks())
        first_load = not self.site_codes
        self.files = state["files"]
        self.data = state["data"]
        self.metadata = state.get("metadata", {})
        self.source_dir = state.get("source_dir")
        self.site_codes = [(site, code) for site, codes in common_codes_by_site(self.files, self.data).items()
                           for code in codes]
        self.tracks.setlist([f"{site} → {code}" for site, code in self.site_codes])
        listbox = self.tracks.component("listbox")
        for index, track in enumerate(self.site_codes):
            if track in selected:
                listbox.selection_set(index)
        if self.site_codes and not listbox.curselection() and (first_load or selected):
            listbox.selection_set(0)
        self._update_launch_state()

    def _selected_tracks(self):
        return [self.site_codes[index] for index in self.tracks.component("listbox").curselection()]

    def _update_launch_state(self, event=None):
        if not self.files:
            message = "Load recordings to choose tracks."
        elif not self.site_codes:
            message = "The loaded recordings have no shared site and code tracks."
        else:
            message = "" if self._selected_tracks() else "Select at least one track."
        self.status.configure(text=message)
        self.launch_button.state(["disabled"] if message else ["!disabled"])

    def launch(self):
        try:
            result = build_statistics_result(self.files, self.data, self._selected_tracks(),
                                             metadata=self.metadata, source_dir=self.source_dir)
        except ValueError as exc:
            messagebox.showerror("Could not compute statistics", str(exc), parent=self.tab)
            return
        self.panel.present(result, Path(self.parent.cwd) / "statistics")
