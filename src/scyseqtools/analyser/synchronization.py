"""
Synchronization likelihood and direction support for the analyser GUI.
"""

import csv
from functools import partial
import io
from pathlib import Path
import re
import tkinter
import tkinter.filedialog
import tkinter.messagebox

import Pmw

from scyseq.information import mutual_information
from scyseq.recurrence import mcr, synchronization_likelihood
from scyseqtools.analyser.kappa import common_codes_by_site
from scyseqtools.analyser.output_files import output_path, write_lines, write_outputs
from scyseqtools.analyser.pairing import Track, validate_pair
from scyseqtools.analyser.save_dialog import resolve_destinations


TABLE_EXT = ".csv"
SEP = ";"
OUTPUT_DIR = "synchronization_likelihood_direction"


def _get_sequence(data, filename, site, code):
    try:
        return data[filename][site][code]
    except KeyError:
        raise ValueError(
            f"Missing site/code {site}/{code} in {filename}."
        ) from None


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
        source_seq = _get_sequence(data, filename, source, source_code)
        target_seq = _get_sequence(data, filename, target, target_code)
        try:
            validate_pair(Track(filename, source, source_code), source_seq,
                          Track(filename, target, target_code), target_seq, metadata)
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


def synchronization_filename(source, target, code, target_code=None):
    """Name the ordered tracks, preserving the shared-code naming convention."""
    if target_code is None or target_code == code:
        parts = (source, target, code)
    else:
        parts = (source, code, target, target_code)
    stem = "_".join(str(part) for part in (*parts, OUTPUT_DIR))
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem) + TABLE_EXT


def to_csv_lines(headers, rows):
    """
    Convert a synchronization table into semicolon-separated CSV lines.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=SEP, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().splitlines(keepends=True)


def default_site_pair(sites):
    """
    Return the preferred source and target pair for the current sites.
    """
    if "Aidant" in sites and "Patient" in sites:
        return "Aidant", "Patient"
    if len(sites) >= 2:
        return sites[0], sites[1]
    if sites:
        return sites[0], ""
    return "", ""


class SynchronizationTool:
    """
    Dedicated analyser tab for synchronization likelihood and direction.
    """

    def __init__(self, parent):
        self.parent = parent
        self.selected_files = []
        self.gdata = {}
        self.metadata = {}
        self.codes_by_site = {}

        self.tab = parent.notebook.add("Synchronization")
        doc_frame = tkinter.LabelFrame(
            self.tab,
            text="Synchronization likelihood and direction",
        )
        tkinter.Label(
            doc_frame,
            text="Compute synchronization likelihood, mutual information, "
                 "and direction for a source-target pair.",
        ).grid(sticky=tkinter.W)
        doc_frame.grid(column=0, row=0, sticky=tkinter.W)

        select_frame = tkinter.Frame(self.tab)
        select_frame.grid(column=0, row=1, sticky=tkinter.W)

        self.source_site, self.source_code = self._add_track_selector(select_frame, "Source", 0)
        self.target_site, self.target_code = self._add_track_selector(select_frame, "Target", 1)

        self.status = tkinter.Label(self.tab)
        self.status.grid(column=0, row=2, sticky=tkinter.W)
        self.launch_button = tkinter.Button(
            self.tab, text="Compute synchronization", command=self.launch,
        )
        self.launch_button.grid(column=0, row=3, sticky=tkinter.W)
        self._update_launch_state()

    def _add_track_selector(self, parent, role, column):
        panel = tkinter.LabelFrame(parent, text=role, padx=4, pady=4)
        panel.grid(column=column, row=0, padx=3, sticky=tkinter.NW)
        site, code = (
            Pmw.ScrolledListBox(panel, labelpos="nw", label_text=label, items=[],
                               listbox_height=4, listbox_width=17,
                               listbox_selectmode="browse", listbox_exportselection=False)
            for label in ("Site", "Code")
        )
        site.grid(column=0, row=0, padx=2)
        code.grid(column=1, row=0, padx=2)
        site.component("listbox").bind(
            "<<ListboxSelect>>", lambda event: self._on_site_selection_change(site, code))
        code.component("listbox").bind(
            "<<ListboxSelect>>", lambda event: self._update_launch_state())
        return site, code

    def _select_value(self, scrolled_listbox, items, value):
        listbox = scrolled_listbox.component("listbox")
        listbox.selection_clear(0, tkinter.END)
        if value in items:
            listbox.selection_set(items.index(value))

    def _selected_value(self, scrolled_listbox):
        selection = scrolled_listbox.getcurselection()
        return selection[0] if selection else ""

    def _on_site_selection_change(self, site, code):
        self._refresh_codes(site, code)
        self._update_launch_state()

    def update_state(self, state):
        """
        Update selectable sites and codes after files are loaded.
        """
        self.selected_files = state["files"]
        self.gdata = state["data"]
        self.metadata = state.get("metadata", {})
        self.codes_by_site = common_codes_by_site(self.selected_files, self.gdata)
        sites = list(self.codes_by_site)
        source, target = self._selected_value(self.source_site), self._selected_value(self.target_site)
        default_source, default_target = default_site_pair(sites)

        if target not in sites or (source in sites and target == source):
            target = ""
        if source not in sites:
            source = next((site for site in (default_source, *sites) if site != target), "")
        if not target:
            target = next((site for site in (default_target, *sites) if site != source), "")

        self.source_site.setlist(sites)
        self.target_site.setlist(sites)
        self._select_value(self.source_site, sites, source)
        self._select_value(self.target_site, sites, target)

        target_codes = self.codes_by_site.get(target, ())
        shared_code = next((code for code in self.codes_by_site.get(source, ())
                            if code in target_codes), "")
        self._refresh_codes(self.source_site, self.source_code, shared_code)
        self._refresh_codes(self.target_site, self.target_code, shared_code)
        self._update_launch_state()

    def _refresh_codes(self, site_selector, code_selector, preferred=""):
        previous = self._selected_value(code_selector)
        codes = self.codes_by_site.get(self._selected_value(site_selector), ())
        code_selector.setlist(codes)
        if previous in codes:
            selected = previous
        elif preferred in codes:
            selected = preferred
        else:
            selected = next(iter(codes), "")
        self._select_value(code_selector, codes, selected)

    def _update_launch_state(self):
        source = self._selected_value(self.source_site)
        target = self._selected_value(self.target_site)
        if not self.selected_files:
            message = "Load at least one recording."
        elif len(self.codes_by_site) < 2:
            message = "Synchronization requires two sites with codes in every loaded recording."
        elif not all(self._selected_value(choice) for choice in
                     (self.source_site, self.source_code, self.target_site, self.target_code)):
            message = "Choose a site and code for Source and Target."
        elif source == target:
            message = "Choose different sites for Source and Target."
        else:
            message = ""
        self.status.configure(text=message)
        self.launch_button.configure(state=tkinter.DISABLED if message else tkinter.NORMAL)

    def launch(self):
        """
        Compute synchronization metrics and write a CSV into the output folder.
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

        initialdir = Path(self.parent.cwd) / OUTPUT_DIR
        try:
            initialdir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            tkinter.messagebox.showerror(
                title="Could not create output folder",
                message=str(exc),
            )
            return

        outdir = tkinter.filedialog.askdirectory(parent=self.parent, initialdir=str(initialdir),
                                                 mustexist=True)
        if not outdir:
            return

        try:
            filename = synchronization_filename(source, target, source_code, target_code)
            path = output_path(outdir, filename)
            destinations = resolve_destinations(self.parent, [(path,)])
            if destinations is None:
                return
            destination, = destinations
            write = partial(write_lines, lines=to_csv_lines(headers, rows), newline="")
            write_outputs([(destination, write)])
        except (OSError, ValueError) as exc:
            tkinter.messagebox.showerror(
                title="Could not write synchronization CSV",
                message=str(exc),
                parent=self.parent,
            )
            return

        tkinter.messagebox.showinfo(title="Synchronization CSV written",
                                    message=str(destination.path), parent=self.parent)
