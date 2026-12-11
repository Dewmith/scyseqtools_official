"""Codebook editor with shared project fields and two independent drafts."""

from datetime import datetime
import json
import math
from pathlib import Path, PureWindowsPath
import re
from shutil import copy2
import stat
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk

from scyseqtools.encoder import htmlreport
from scyseqtools.encoder.codebookdraft import project_errors
from scyseqtools.encoder.codebookwidgets import CodebookViewport
from scyseqtools.encoder.continuouscode import ContinuousCodeEditor
from scyseqtools.encoder.project import JOD_FILETYPES, check_writable, publish_new_file
from scyseqtools.encoder.projectdialog import ProjectSelectors
from scyseqtools.encoder.utils import focus_widget


VERSION = "0.9"
ITEMSEP = r"""[ ,;:/'"-]"""


class NewCode(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=("7p", "3p", "7p", "7p"))
        self.application = parent
        self._saved_discontinuous = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        self.project_session = ProjectSelectors(
            self, parent.project, parent.recent_selection(), raters=False, inline=True,
        )
        self.project_session.grid(row=0, column=0, sticky="ew", pady=(0, "4p"))
        self._initial_selection = self.project_session.get()

        project = ttk.LabelFrame(self, text="Project", style="Section.TLabelframe", padding="6p")
        project.grid(row=1, column=0, sticky="ew", pady=(0, "4p"))
        project.columnconfigure(1, weight=1)
        self.project_name = tk.StringVar(master=self)
        ttk.Label(project, text="Name:").grid(row=0, column=0, sticky="w", padx=(0, "6p"))
        self.name_entry = ttk.Entry(project, textvariable=self.project_name, width=20)
        self.name_entry.grid(row=0, column=1, sticky="ew", pady=(0, "3p"))
        ttk.Label(project, text="Description:").grid(row=1, column=0, sticky="nw", padx=(0, "6p"))
        self.description_text = ttk.Text(project, height=2, width=20, wrap="word")
        self.description_text.grid(row=1, column=1, sticky="ew")
        for sequence in ("<Tab>", "<Shift-Tab>"):
            self.description_text.bind(sequence, self._leave_description)
        if self.tk.call("tk", "windowingsystem") == "x11":
            self.description_text.bind("<ISO_Left_Tab>", self._leave_description)
        description_bar = ttk.Scrollbar(project, orient="vertical", command=self.description_text.yview)
        description_bar.grid(row=1, column=2, sticky="ns")
        self.description_text.configure(yscrollcommand=description_bar.set)

        self.modes = ttk.Notebook(self)
        self.modes.grid(row=2, column=0, sticky="nsew")
        tab_size = {
            "width": min(self.winfo_pixels("735p"), self.winfo_screenwidth() * 9 // 10),
            "height": min(self.winfo_pixels("411p"), self.winfo_screenheight() * 3 // 5),
        }
        self.discontinuous = DiscontinuousCodeEditor(self.modes, **tab_size)
        self.continuous = ContinuousCodeEditor(self.modes, **tab_size)
        self.modes.add(self.discontinuous, text="Discontinuous coding")
        self.modes.add(self.continuous, text="Continuous coding")
        self.modes.enable_traversal()

        self.save_button = ttk.Button(self, text="Save code", command=self.record_all, bootstyle="primary")
        self.save_button.grid(row=3, column=0, sticky="e", pady=("5p", 0))

    def focus_first_field(self):
        focus_widget(self.name_entry)

    @staticmethod
    def _leave_description(event):
        field = event.widget
        backward = event.state & 1 or event.keysym == "ISO_Left_Tab"
        following = field.tk_focusPrev() if backward else field.tk_focusNext()
        following.focus_set()
        return "break"

    def _project_fields(self):
        return (self.project_name.get(), self.description_text.get("1.0", "end-1c"),
                self.project_session.get())

    def _fixed_snapshot(self):
        editor = self.discontinuous
        return (
            self._project_fields(), editor.period.get(),
            tuple((name, tuple(items)) for name, items in editor.codes.items()),
            tuple((name, tuple(codes)) for name, codes in editor.sites.items()),
        )

    def has_input(self):
        """Check both tabs, including inputs in the tab that is out of view."""
        if self.continuous.has_input() or self.discontinuous.has_unfinished():
            return True
        if self._saved_discontinuous is not None:
            return self._fixed_snapshot() != self._saved_discontinuous
        name, description, selection = self._project_fields()
        return bool(name or description or selection != self._initial_selection
                    or self.discontinuous.period.get() or self.discontinuous.codes
                    or self.discontinuous.sites)

    def record_all(self):
        if self.modes.select() == str(self.continuous):
            try:
                self.prepare_continuous_draft()
            except ValueError as error:
                messagebox.showerror("Invalid continuous codebook", str(error), parent=self)
            else:
                messagebox.showinfo(
                    "Continuous codebook ready",
                    "The continuous codebook is valid. File saving is unavailable during this phase. "
                    "Your draft remains open in the editor.",
                    parent=self,
                )
            return
        self._save_discontinuous()

    def prepare_continuous_draft(self):
        if self.continuous.has_unfinished_code() or self.continuous.has_unfinished_subject():
            raise ValueError("Record or clear the unfinished code or subject assignment before saving.")
        project = self.application.project
        return self.continuous.draft.prepare_codebook(*self._project_fields(),
                                                      project_id=project.id if project else None)

    def _save_discontinuous(self):
        editor = self.discontinuous
        project_name, description, selection = self._project_fields()
        try:
            if editor.has_unfinished():
                raise ValueError("Record or clear the unfinished code or recording site before saving.")
            specs = _fixed_specs(project_name, description, editor.period.get(), editor.codes, editor.sites)
        except ValueError as error:
            messagebox.showerror("Invalid coding framework", str(error), parent=self)
            return

        project = self.application.project
        folder = (self.application.prepare_output_folder("codebooks", selection, self)
                  if project else self.application.browse_folder())
        filename = filedialog.asksaveasfilename(
            parent=self, initialdir=folder, initialfile=_suggested_filename(project_name),
            defaultextension=".jod", filetypes=JOD_FILETYPES, confirmoverwrite=False,
        )
        if not filename:
            return
        if not filename.lower().endswith(".jod"):
            filename += ".jod"
        specs["filename"] = filename
        path = Path(filename)
        report = path.with_suffix(".html")
        try:
            replacements = _existing_outputs((path, report), project.root if project else None)
            if replacements and not messagebox.askyesno(
                "Replace codebook files",
                "Replace these existing files?\n\n" + "\n".join(output.name for output in replacements),
                parent=self, default="no",
            ):
                return
            _write_codebook(path, report, specs, replacements)
        except (OSError, ValueError, RuntimeError) as error:
            messagebox.showerror("Cannot save code", str(error), parent=self)
            return

        if self.continuous.has_input():
            self._saved_discontinuous = self._fixed_snapshot()
            messagebox.showinfo("Code saved", f"Saved {path.name}. Your continuous draft remains open.",
                                parent=self)
        else:
            self.application.finish_new_code()


class DiscontinuousCodeEditor(CodebookViewport):
    def __init__(self, parent, **size):
        super().__init__(parent, **size)
        self.content.configure(padding="6p")
        self.content.columnconfigure(0, weight=1)
        ttk.Label(self.content, text="Record observations at fixed intervals.").grid(
            row=0, column=0, sticky="w", pady=(0, "5p"),
        )
        self.period = tk.StringVar(master=self)
        self.tmpcode = tk.StringVar(master=self)
        self.tmpitems = tk.StringVar(master=self)
        self.tmpsite = tk.StringVar(master=self)
        self.codes = {}
        self.sites = {}
        self._make_sampling()
        self._make_codes()
        self._make_sites()

    def _section(self, title, row):
        frame = ttk.LabelFrame(self.content, text=title, style="Section.TLabelframe", padding="6p")
        frame.grid(row=row, column=0, sticky="ew", pady=(0, "5p"))
        return frame

    def _make_sampling(self):
        frame = self._section("Specifications", 1)
        frame.columnconfigure(2, weight=1)
        ttk.Label(frame, text="Sampling interval (seconds):").grid(row=0, column=0, sticky="w")
        self.period_entry = ttk.Entry(frame, textvariable=self.period, width=8)
        self.period_entry.grid(row=0, column=1, padx="6p")
        ttk.Label(frame, text="Enter 2 to record one observation every 2 seconds.",
                  wraplength="160p", justify="left").grid(row=0, column=2, sticky="w")

    def _make_codes(self):
        frame = self._section("Coding definitions", 2)
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=2)
        ttk.Label(frame, text="Code name:").grid(row=0, column=0, sticky="w")
        self.code_entry = ttk.Entry(frame, textvariable=self.tmpcode, width=14)
        self.code_entry.grid(row=1, column=0, sticky="ew", padx=(0, "6p"))
        ttk.Label(frame, text="List of items:").grid(row=0, column=1, sticky="w")
        self.items_entry = ttk.Entry(frame, textvariable=self.tmpitems, width=20)
        self.items_entry.grid(row=1, column=1, sticky="ew", padx=(0, "6p"))
        self.code_button = ttk.Button(frame, text="Record", command=self.record_code, bootstyle="primary outline")
        self.code_button.grid(row=1, column=2, sticky="e")
        ttk.Label(frame, text="Separate items with commas (e.g. still, moving).").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(2, 0),
        )
        self.recorded_codes = _RecordedRows(frame, "Recorded codes", self.delete_code)
        self.recorded_codes.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(5, 0))

    def _make_sites(self):
        frame = self._section("Recording sites", 3)
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=2)
        ttk.Label(frame, text="Recording site:").grid(row=0, column=0, sticky="w")
        self.site_entry = ttk.Entry(frame, textvariable=self.tmpsite, width=14)
        self.site_entry.grid(row=1, column=0, sticky="new", padx=(0, "6p"))
        ttk.Label(frame, text="Available codes:").grid(row=0, column=1, sticky="w")
        choices = ttk.Frame(frame)
        choices.grid(row=1, column=1, sticky="new", padx=(0, "6p"))
        self.codelist = ttk.Listbox(choices, selectmode=tk.MULTIPLE, exportselection=False,
                                   width=14, height=4)
        self.codelist.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(choices, orient="vertical", command=self.codelist.yview)
        bar.pack(side="right", fill="y")
        self.codelist.configure(yscrollcommand=bar.set)
        self.site_button = ttk.Button(frame, text="Record", command=self.record_site, bootstyle="primary outline")
        self.site_button.grid(row=1, column=2, sticky="ne")
        ttk.Label(frame, text="Name the site and select one or more available codes.").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(2, 0),
        )
        self.recorded_sites = _RecordedRows(frame, "Recorded sites", self.delete_site)
        self.recorded_sites.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(5, 0))

    def has_unfinished(self):
        return bool(self.tmpcode.get() or self.tmpitems.get() or self.tmpsite.get()
                    or self.codelist.curselection())

    def record_code(self):
        name = self.tmpcode.get().strip()
        items = [item for item in re.split(ITEMSEP, self.tmpitems.get().strip()) if item]
        if not name or not items:
            messagebox.showinfo("Bad code", "Enter a code name and at least one item.", parent=self)
        elif name in self.codes:
            messagebox.showinfo("Bad code", "Code name already exists.", parent=self)
        else:
            self.codes[name] = items
            self.recorded_codes.put(name, f"{name} = " + " / ".join(items))
            self.codelist.insert("end", name)
            self.tmpcode.set("")
            self.tmpitems.set("")

    def record_site(self):
        name = self.tmpsite.get()
        codes = [self.codelist.get(index) for index in self.codelist.curselection()]
        if not name.strip():
            messagebox.showinfo("Bad selection", "You should give a site name.", parent=self)
        elif not codes:
            messagebox.showinfo("Bad selection", "You should select at least one code.", parent=self)
        else:
            self.sites[name] = codes
            self.recorded_sites.put(name, f"{name} = " + " | ".join(codes))
            self.tmpsite.set("")
            self.codelist.selection_clear(0, "end")

    def delete_code(self, name):
        if any(name in codes for codes in self.sites.values()):
            messagebox.showerror("Cannot delete code", "Remove the recording sites using this code first.",
                                 parent=self)
            return
        index = list(self.codes).index(name)
        del self.codes[name]
        self.codelist.delete(index)
        self.recorded_codes.remove(name)

    def delete_site(self, name):
        del self.sites[name]
        self.recorded_sites.remove(name)


class _RecordedRows(ttk.LabelFrame):
    """Keep the fixed-interval editor's inline recorded labels and Delete buttons."""

    def __init__(self, parent, title, delete):
        super().__init__(parent, text=title, padding=4)
        self.rows = {}
        self.delete = delete

    def put(self, name, summary):
        if name in self.rows:
            self.rows[name][1].configure(text=summary)
            return
        row = ttk.Frame(self)
        row.pack(fill="x", pady=2)
        ttk.Button(row, text="Delete", command=lambda: self.delete(name)).pack(side="left", padx=(0, 6))
        label = ttk.Label(row, text=summary, justify="left")
        label.pack(side="left", fill="x", expand=True)
        label.bind("<Configure>", lambda event: label.configure(wraplength=event.width))
        self.rows[name] = row, label

    def remove(self, name):
        row, _label = self.rows.pop(name)
        row.destroy()


def _fixed_specs(project_name, description, interval, codes, sites):
    errors = project_errors(project_name, description)
    try:
        period = float(interval)
    except ValueError:
        period = 0
    if not math.isfinite(period) or period <= 0:
        errors.append("Enter a numeric, finite period greater than zero seconds.")
    if not codes:
        errors.append("Enter at least one code.")
    if not sites:
        errors.append("Enter at least one recording site.")
    if errors:
        raise ValueError("\n".join(errors))
    return {
        "date": datetime.now().strftime("%c"),
        "version": VERSION,
        "project": project_name,
        "description": description,
        "period": period,
        "codes": codes,
        "sites": sites,
    }


def _suggested_filename(project_name):
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", project_name).strip(" .") or "codebook"
    filename = stem + ".jod"
    return f"_{filename}" if PureWindowsPath(filename).is_reserved() else filename


def _existing_outputs(paths, project_root):
    existing = {}
    for path in paths:
        check_writable(path, project_root)
        if (revision := _output_revision(path)) is not None:
            existing[path] = revision
    return existing


def _output_revision(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"{path.name} is not a regular file. Choose a different name.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _publish_output(staged, destination, replacements):
    if destination in replacements:
        if _output_revision(destination) != replacements[destination]:
            raise FileExistsError(f"{destination.name} changed while you were saving. Choose the location again.")
        staged.replace(destination)
    else:
        publish_new_file(staged, destination)


def _write_codebook(path, report, specs, replacements):
    """Stage both outputs and publish the JOD after its companion is ready."""
    with TemporaryDirectory(dir=path.parent, prefix=".scyseq-") as directory:
        staged = Path(directory)
        data_file = staged / "codebook.jod"
        report_file = staged / "report.html"
        data_file.write_text(json.dumps(specs), encoding="utf-8")
        report_file.write_text(htmlreport.to_html_report(specs), encoding="utf-8")

        previous_report = staged / "previous.html"
        if report in replacements:
            copy2(report, previous_report)
        _publish_output(report_file, report, replacements)
        written_report = _output_revision(report)
        try:
            _publish_output(data_file, path, replacements)
        except (OSError, ValueError):
            if written_report is not None and _output_revision(report) == written_report:
                if previous_report.exists():
                    previous_report.replace(report)
                else:
                    report.unlink(missing_ok=True)
            raise
