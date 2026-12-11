"""Tk controls for confirming project folder mappings and coding context."""

from copy import deepcopy
import json
from tkinter import filedialog, messagebox, simpledialog

import ttkbootstrap as ttk

from scyseqtools.encoder.project import (
    JOD_FILETYPES, Selection, folder_id, next_id, validate_descriptor,
)


class ProjectSelectors(ttk.LabelFrame):
    def __init__(self, parent, project, selection, *, raters=True, on_change=None, inline=False):
        super().__init__(parent, text="Project session", style="Section.TLabelframe", padding=8)
        self.project = project
        self.on_change = on_change
        self.boxes = {}
        labels = ("Participant", "Session", "Rater") if raters else ("Participant", "Session")
        for column, label in enumerate(labels):
            label_column = column * 2 if inline else column
            box_row, box_column = (0, label_column + 1) if inline else (1, column)
            ttk.Label(self, text=label).grid(row=0, column=label_column, sticky="w", padx=4)
            box = ttk.Combobox(self, state="readonly" if project else "disabled",
                               width=26 if label == "Rater" else 16)
            box.grid(row=box_row, column=box_column, sticky="ew", padx=4)
            box.bind("<<ComboboxSelected>>", self._changed)
            self.boxes[label] = box
            self.columnconfigure(box_column, weight=1)
        if project:
            self.set(selection)

    def get(self):
        if self.project is None:
            return Selection()
        participants = {key: item["folder"] for key, item in self.project.participants.items()}
        participant = folder_id(participants, self.boxes["Participant"].get())
        session = folder_id(self.project.sessions(participant), self.boxes["Session"].get())
        rater = ""
        if "Rater" in self.boxes:
            label = self.boxes["Rater"].get()
            rater = next((key for key, value in self.rater_options().items() if value == label), "")
        return Selection(participant, session, rater)

    def rater_options(self):
        options = {}
        for key, folder in self.project.raters.items():
            name = self.project.rater_names.get(key)
            options[key] = f"{name} ({key} · {folder})" if name else f"{key} · {folder}"
        return options

    def set(self, selection):
        participants = {key: item["folder"] for key, item in self.project.participants.items()}
        options = {
            "Participant": (participants, selection.participant),
            "Session": (self.project.sessions(selection.participant), selection.session),
            "Rater": (self.rater_options(), selection.rater),
        }
        for label, box in self.boxes.items():
            folders, key = options[label]
            box.configure(values=("", *folders.values()))
            box.set(folders.get(key, ""))

    def _changed(self, event):
        selection = self.get()
        if event.widget == self.boxes["Participant"]:
            selection = Selection(selection.participant, rater=selection.rater)
        self.set(selection)
        if self.on_change:
            self.on_change()

    def freeze(self, *, session_only=False):
        for label, box in self.boxes.items():
            if not session_only or label != "Rater":
                box.configure(state="disabled")


class LegacyRaterDialog(simpledialog.Dialog):
    def __init__(self, parent, name, candidates):
        self.rater_name = name
        self.candidates = candidates
        super().__init__(parent, "Confirm existing rater folder")

    def body(self, parent):
        ttk.Label(parent, text=f"Select the folder to reuse for {self.rater_name}.").pack(anchor="w")
        self.folders = ttk.Listbox(parent, width=65, height=min(6, len(self.candidates)), exportselection=False)
        self.folders.pack(fill="x", pady=5)
        for candidate in self.candidates:
            ids = f" ({', '.join(sorted(candidate.ids))})" if candidate.ids else ""
            self.folders.insert("end", f"{candidate.folder}{ids}")
        self.evidence = ttk.Label(parent, wraplength=450, justify="left")
        self.evidence.pack(fill="x")
        self.folders.bind("<<ListboxSelect>>", self._show_evidence)
        if (len(self.candidates) == 1 and len(self.candidates[0].names) == 1
                and len(self.candidates[0].ids) <= 1):
            self.folders.selection_set(0)
            self._show_evidence()
        return self.folders

    def _show_evidence(self, event=None):
        selected = self.folders.curselection()
        if selected:
            candidate = self.candidates[selected[0]]
            names = ", ".join(sorted(candidate.names.values(), key=str.casefold))
            locations = "\n".join(str(path) for path in candidate.locations)
            self.evidence.configure(text=f"Recorded names: {names or 'None'}\n{locations}")

    def validate(self):
        return bool(self.folders.curselection())

    def apply(self):
        self.result = self.candidates[self.folders.curselection()[0]]


class FolderNameDialog(simpledialog.Dialog):
    def __init__(self, parent, label, value, suggestions):
        self.label = label
        self.value = value
        self.suggestions = suggestions
        super().__init__(parent, label)

    def body(self, parent):
        ttk.Label(parent, text=self.label).grid(row=0, column=0, padx=5, pady=5)
        self.entry = ttk.Combobox(parent, values=self.suggestions, width=33)
        self.entry.set(self.value)
        self.entry.grid(row=0, column=1, padx=5, pady=5)
        return self.entry

    def validate(self):
        return bool(self.entry.get().strip())

    def apply(self):
        self.result = self.entry.get().strip()


def folder_suggestions(root, parents):
    """Suggest names from the tree while leaving every mapping for confirmation."""
    folders = set()
    for parent in parents:
        try:
            folders.update(item.name for item in parent.iterdir()
                           if item.is_dir() and item.resolve().is_relative_to(root))
        except (OSError, RuntimeError):
            continue
    return sorted(folders, key=str.casefold)


class ProjectDetails(simpledialog.Dialog):
    def __init__(self, parent, project, *, media_folders=()):
        self.project = project
        self.spec = deepcopy(project.spec)
        if media_folders:
            participant, session = media_folders
            validate = deepcopy(self.spec)
            key = folder_id({key: item["folder"] for key, item in validate["participants"].items()},
                            participant) or next_id(validate["participants"], "P")
            sessions = validate["participants"].setdefault(key, dict(folder=participant, sessions={}))["sessions"]
            if not folder_id(sessions, session):
                sessions[next_id(sessions, "S")] = session
            try:
                validate_descriptor(validate)
            except ValueError:
                pass  # The user can enter a valid mapping manually.
            else:
                self.spec = validate
        title = "Project Details" if project.revision is not None else "New Project"
        super().__init__(parent, title)

    def body(self, parent):
        parent.columnconfigure(1, weight=1)
        self.name = self._field(parent, 1, "Project name", self.spec["name"])
        self._field(parent, 0, "Project folder", str(self.project.root), readonly=True)
        self.description = self._field(parent, 2, "Description", self.spec.get("description", ""))
        ttk.Button(parent, text="Copy from codebook…", command=self._copy_description).grid(
            row=3, column=1, sticky="w", padx=5, pady=(0, 4))
        panel = ttk.LabelFrame(parent, text="Folder mappings", style="Section.TLabelframe", padding=8)
        panel.grid(row=4, column=0, columnspan=2, padx=5, pady=5, sticky="ew")
        self.tree = ttk.Treeview(panel, columns=("folder",), height=8, selectmode="browse")
        self.tree.heading("#0", text="Mapping and ID")
        self.tree.heading("folder", text="Folder")
        self.tree.column("#0", width=145)
        self.tree.column("folder", width=235)
        scroll = ttk.Scrollbar(panel, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, columnspan=4, sticky="ew")
        scroll.grid(row=0, column=4, sticky="ns")
        for column, (label, action) in enumerate((
            ("Add participant…", lambda: self._mapping("P")),
            ("Add session…", lambda: self._mapping("S")),
            ("Add rater…", lambda: self._mapping("R")),
            ("Edit folder…", self._edit),
        )):
            ttk.Button(panel, text=label, command=action).grid(row=1, column=column, padx=2, pady=(5, 0))
        self._refresh()
        return self.name

    def _field(self, parent, row, label, value, readonly=False):
        ttk.Label(parent, text=label).grid(row=row, column=0, padx=5, pady=4, sticky="w")
        entry = ttk.Entry(parent, width=48)
        entry.insert(0, value)
        if readonly:
            entry.configure(state="readonly")
        entry.grid(row=row, column=1, padx=5, pady=4, sticky="ew")
        return entry

    def buttonbox(self):
        box = ttk.Frame(self, padding=5)
        ttk.Button(box, text="Save Project", command=self.ok, bootstyle="primary").pack(side="left", padx=4)
        ttk.Button(box, text="Cancel", command=self.cancel).pack(side="left", padx=4)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)
        box.pack()

    def _copy_description(self):
        name = filedialog.askopenfilename(parent=self, initialdir=self.project.browse("codebooks"),
                                          filetypes=JOD_FILETYPES)
        if name:
            try:
                with open(name, encoding="utf-8") as stream:
                    description = json.load(stream)["description"]
                if not isinstance(description, str):
                    raise ValueError("The codebook description must be text.")
            except (OSError, ValueError, KeyError, TypeError) as error:
                messagebox.showerror("Cannot read codebook description", str(error), parent=self)
                return
            self.description.delete(0, "end")
            self.description.insert(0, description)

    def _refresh(self, selected=""):
        self.tree.delete(*self.tree.get_children())
        for participant, item in self.spec["participants"].items():
            self.tree.insert("", "end", iid=participant, text=f"Participant {participant}",
                             values=(item["folder"],), open=True)
            for session, folder in item["sessions"].items():
                self.tree.insert(participant, "end", iid=f"{participant}/{session}",
                                 text=f"Session {session}", values=(folder,))
        for rater, folder in self.spec["raters"].items():
            self.tree.insert("", "end", iid=rater, text=f"Rater {rater}", values=(folder,))
        if selected:
            self.tree.selection_set(selected)
            self.tree.see(selected)

    def _edit(self):
        selected = next(iter(self.tree.selection()), "")
        if selected:
            self._mapping("S" if "/" in selected else selected[0], selected)

    def _mapping(self, kind, editing=""):
        spec = deepcopy(self.spec)
        participants = spec["participants"]
        roots = [self.project.root / name for name in ("media", "codebooks", "data")]
        parent = (editing or next(iter(self.tree.selection()), "")).split("/")[0]
        if kind == "P":
            label = "Participant folder"
            key = editing or next_id(participants, kind)
            old = participants.get(key, {}).get("folder", "")
        elif kind == "S":
            if parent not in participants:
                messagebox.showinfo("Add session", "Select its participant first.", parent=self)
                return
            label = "Session folder"
            entries = participants[parent]["sessions"]
            key = editing.split("/")[-1] if editing else next_id(entries, kind)
            old = entries.get(key, "")
            roots = [root / participants[parent]["folder"] for root in roots]
        else:
            label = "Rater folder"
            entries = spec["raters"]
            key = editing or next_id(entries, kind)
            old = entries.get(key, "")
            roots = [roots[-1] / item["folder"] / session
                     for item in participants.values() for session in item["sessions"].values()]
        suggestions = folder_suggestions(self.project.root, roots)
        folder = FolderNameDialog(self, label, old, suggestions).result
        if not folder:
            return
        if kind == "P":
            participants.setdefault(key, {"sessions": {}})["folder"] = folder
        else:
            entries[key] = folder
        try:
            validate_descriptor(spec)
        except ValueError as error:
            messagebox.showerror("Invalid folder mapping", str(error), parent=self)
            return
        self.spec = spec
        self._refresh(f"{parent}/{key}" if kind == "S" else key)

    def validate(self):
        self.spec["name"] = self.name.get().strip()
        self.spec["description"] = self.description.get().strip()
        try:
            self.result = self.project.save(self.spec)
        except (OSError, ValueError, RuntimeError) as error:
            messagebox.showerror("Cannot save project", str(error), parent=self)
            return False
        return True
