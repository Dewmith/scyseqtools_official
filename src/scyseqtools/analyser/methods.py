"""
Module to deal with the methods exposed by symbolix
"""
from collections.abc import Callable
import copy
import csv
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from io import StringIO
import json
from pathlib import Path
from tkinter import messagebox

import ttkbootstrap as ttk

from scyseqtools.analyser.exports import SequenceExports, TableExport
from scyseqtools.analyser.output_files import (
    analysis_filename, output_path, safe_output_filename, write_lines, write_outputs,
)
from scyseqtools.analyser.pairing import Track
from scyseqtools.analyser.parameters import Parameter
from scyseqtools.analyser.reports import AnalysisResult, report_start, report_table
from scyseqtools.analyser.resultpanel import ExportFooter, scrollable_page
from scyseqtools.analyser.visualizations import INDEPENDENCE, set_choices


def _as_codix_writer_sequences(dico_seqs):
    """
    Adapt analyser sequence mappings to the shape accepted by write_codix.
    """
    return {
        site: list(codes.items()) if hasattr(codes, 'items') else codes
        for site, codes in dico_seqs.items()
    }


def _sequence_values(sequence):
    return sequence.ivals.tolist()


def _sequence_alphabet(sequence):
    return list(sequence.alphabet.svals)


def _codix_container(source_metadata, dico_seqs):
    """
    Build a Codix record for analyser-generated sequence outputs.
    """
    container = copy.deepcopy(source_metadata) if source_metadata else {}
    container.setdefault('history', [])
    container.setdefault('media', '')
    container.setdefault('times', [])
    container.setdefault('comments', [])
    container.setdefault('version', '0.9')

    code = copy.deepcopy(container.get('code', {}))
    code['codes'] = {}
    code['sites'] = {}

    data = {}
    for site, code_sequences in _as_codix_writer_sequences(dico_seqs).items():
        data[site] = {}
        code['sites'][site] = []
        for codename, sequence in code_sequences:
            code['sites'][site].append(codename)
            code['codes'][codename] = _sequence_alphabet(sequence)
            data[site][codename] = _sequence_values(sequence)

    container['code'] = code
    container['data'] = data
    container['history'].append(
        (datetime.now().strftime('%c'), 'cdx-analyzer', '')
    )
    return container


def write_codix_export(fname, dico_seqs, source_metadata=None):
    """
    Write analyser-generated Codix data while preserving source metadata.
    """
    container = _codix_container(source_metadata, dico_seqs)
    with open(fname, 'w', encoding='utf-8') as datafile:
        json.dump(container, datafile)


@dataclass(frozen=True)
class _CodixReport:
    title: str
    filename: str
    files: list[tuple[str, str, Callable[[Path], None]]]

    def output_groups(self, folder):
        codix = [(output_path(folder, filename),) for _, filename, _ in self.files]
        return [*codix, (output_path(folder, self.filename),)]

    def write(self, _folder, *, destinations):
        *codix, report = destinations
        outputs, rows = [], []
        for destination, (source, _, write) in zip(codix, self.files, strict=True):
            outputs.append((destination, write))
            rows.append((source, destination.path.name))
        outputs.append((report, partial(write_lines, lines=self._html(rows), newline="")))
        write_outputs(outputs)

    def _html(self, rows):
        yield from report_start(self.title)
        yield from report_table(("Source recording", "CDX output"), rows, caption="Exported recordings")
        yield '</main></html>'


class Method():
    """
    Main class to represent the methods exposed by symbolix
    """
    def __init__(self, name, meth, parent):
        """
        Define the method with its tab and own method
        """
        # Inputs
        self.gdata = {}
        self.metadata = {}
        self.source_dir = None
        self.selected_files = []
        self.parameters = []

        self.name = name
        self.title = name.replace('_', ' ').title()
        page = parent.notebook.add(self.title)
        self.footer = ExportFooter(page)
        self.footer.pack(side="bottom", fill="x", pady=(6, 0))
        self.tab = scrollable_page(page)
        self.parent = parent
        doc_lines = meth.__doc__
        self.method = meth
        args = {k: v for k, v in meth.__annotations__.items() if k != "return"}

        # Documentation
        doc_frame = ttk.LabelFrame(self.tab, text='Documentation', style='Section.TLabelframe', padding=8)
        ttk.Label(doc_frame, text=doc_lines, justify='left').grid(sticky='w')
        doc_frame.grid(column=0, row=0, sticky='ew', pady=(0, 8))

        for param in args.items():
            par = Parameter(*param, self)
            par.frame.grid(sticky='ew', pady=(0, 6))
            self.parameters.append(par)

        launch_but = ttk.Button(self.tab, text='Launch', command=self.launch, bootstyle='primary')
        launch_but.grid(sticky='w', pady=(2, 0))

        if self.name == "mutual_information":
            graph_controls = ttk.Frame(self.tab, padding=(0, 8))
            graph_controls.grid(sticky="w")
            ttk.Label(graph_controls, text="Recording").pack(side="left")
            self.graph_recording = ttk.Combobox(graph_controls, state="readonly", width=28)
            self.graph_recording.pack(side="left", padx=6)
            self.graph_button = ttk.Button(graph_controls, text="View contributions",
                                           command=self.view_contributions, state="disabled")
            self.graph_button.pack(side="left")

    def view_contributions(self):
        filename = self.graph_recording.get()
        try:
            selections = [param.value.get() for param in self.parameters]
        except IndexError:
            messagebox.showerror("Could not view contributions",
                                 "Select a site and code for both inputs.", parent=self.tab)
            return
        first, second = (Track(filename, item["site"], item["code"]) for item in selections)
        self.parent.visualizations_tool.open_graph(INDEPENDENCE, first, second,
                                                   dialog_parent=self.tab)

    def launch(self):
        """Calculate a result and offer to export it."""
        try:
            if not self.selected_files:
                raise ValueError("Load at least one recording.")
            in_params = {param.name: param.get() for param in self.parameters}
            result = self._report(self.method(self.method, **in_params))
        except (IndexError, KeyError):
            messagebox.showerror("Could not run analysis", "Select a site and code for each sequence.",
                                 parent=self.tab)
            return
        except (ArithmeticError, TypeError, ValueError, csv.Error) as exc:
            messagebox.showerror("Could not run analysis", str(exc), parent=self.tab)
            return

        self.footer.set_result(result, Path(self.parent.cwd) / self.name)
        self.footer.export()

    def _report(self, output):
        if isinstance(output, TableExport):
            with StringIO("".join(output.lines), newline="") as stream:
                headers, *rows = csv.reader(stream, delimiter=";")
            return AnalysisResult(self.title, safe_output_filename(output.filename), headers, rows, [])
        if isinstance(output, SequenceExports):
            files = []
            for source, export in zip(self.selected_files, output.files, strict=True):
                writer = partial(write_codix_export, dico_seqs=export.sequences_by_site,
                                 source_metadata=self.metadata.get(source))
                files.append((source, safe_output_filename(export.filename), writer))
            filename = analysis_filename((self.name, "report"), sorted(name for _, name, _ in files),
                                         extension=".html")
            return _CodixReport(self.title, filename, files)
        raise TypeError(f"Unsupported analysis result type: {type(output).__name__}")

    def update_state(self, state):
        """
        Update the interface on the basis of application changes
        """
        # FIXME: this could certainly use self.parent.selected_files etc. but
        # need to change parameters
        self.selected_files = state['files']
        self.gdata = state['data']
        self.metadata = state.get('metadata', {})
        self.source_dir = state.get('source_dir')
        for param in self.parameters:
            param.update(state)
        if self.name == "mutual_information":
            set_choices(self.graph_recording, self.selected_files)
            self.graph_button.state(["!disabled"] if self.selected_files else ["disabled"])
