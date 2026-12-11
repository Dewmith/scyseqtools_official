"""Code and subject definition controls for the continuous coding tab."""

import tkinter as tk
from tkinter import messagebox
from typing import NamedTuple

import ttkbootstrap as ttk

from scyseqtools.encoder.codebookdraft import BEHAVIOR_TYPES, ContinuousDraft
from scyseqtools.encoder.codebookwidgets import CodebookViewport, WHEEL_EVENTS, scroll_editor


_TYPE_VALUES = {label: value for value, label in BEHAVIOR_TYPES.items()}
_TYPE_STYLES = {
    "state": ("CodebookState.TCombobox", "#e0eeff"),
    "event": ("CodebookEvent.TCombobox", "#ffecd5"),
}
_EVENT_COLOR = "#ed8a19"


class _BehaviorRow(NamedTuple):
    name: ttk.Entry
    kind: ttk.Combobox
    remove: ttk.Button


class ContinuousCodeEditor(CodebookViewport):
    def __init__(self, parent, **size):
        super().__init__(parent, **size)
        self.draft = ContinuousDraft()
        self.behavior_rows = []
        self.subject_choices = {}
        self._editing_code = None
        self._editing_subject = None
        self._compact = None

        style = ttk.Style()
        for name, tint in _TYPE_STYLES.values():
            style.map(name, fieldbackground=[("readonly", tint)],
                      selectbackground=[("readonly", "!focus", tint)],
                      selectforeground=[("readonly", "!focus", style.colors.inputfg)])
        style.configure("CodebookHeading.TLabel", background=style.colors.light)
        style.configure("Codebook.Treeview.Heading", background=style.colors.light)

        self.content.configure(padding="6p")
        self.content.columnconfigure(0, weight=1)
        ttk.Label(self.content, text="Mark states and events at the time they happen.").grid(
            row=0, column=0, sticky="w", pady=(0, "5p"),
        )
        self._make_definitions()
        self._make_subjects()
        self._make_summaries()
        self.content.bind("<Configure>", self._reflow, add="+")

    def _make_definitions(self):
        section = ttk.LabelFrame(self.content, text="Coding definitions",
                                 style="Section.TLabelframe", padding="6p")
        section.grid(row=1, column=0, sticky="ew", pady=(0, "5p"))
        section.columnconfigure(0, weight=3)
        self._definitions = section

        editor = ttk.Frame(section)
        editor.grid(row=0, column=0, sticky="nsew")
        editor.columnconfigure(1, weight=1)
        ttk.Label(editor, text="Code name:").grid(row=0, column=0, sticky="w", padx=(0, "6p"))
        self.code_name = tk.StringVar(master=self)
        self.code_entry = ttk.Entry(editor, textvariable=self.code_name, width=20)
        self.code_entry.grid(row=0, column=1, sticky="ew")

        table = ttk.Frame(editor, borderwidth=1, relief="solid")
        table.grid(row=1, column=0, columnspan=2, sticky="ew", pady="4p")
        self.behavior_viewport = CodebookViewport(table, height="112p")
        self.behavior_viewport.pack(fill="both", expand=True)
        rows = self.behavior_viewport.content
        rows.columnconfigure(0, weight=3)
        rows.columnconfigure(1, weight=2)
        for column, heading in enumerate(("Item name", "Behavior type", "Remove")):
            ttk.Label(rows, text=heading, style="CodebookHeading.TLabel", padding=("4p", "2p")).grid(
                row=0, column=column, sticky="ew",
            )

        actions = ttk.Frame(editor)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.add_item_button = ttk.Button(actions, text="Add item", command=self.add_item)
        self.add_item_button.pack(side="left")
        self.record_code_button = ttk.Button(actions, text="Record code", command=self.record_code,
                                             bootstyle="primary")
        self.record_code_button.pack(side="right")
        self.clear_code_button = ttk.Button(actions, text="Clear", command=self.clear_code)
        self.clear_code_button.pack(side="right", padx="4p")

        self._legend_divider = ttk.Separator(section, orient="vertical")
        self._legend = self._make_legend(section)

    def _make_legend(self, parent):
        legend = ttk.Frame(parent)
        ttk.Label(legend, text="Legend", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, "4p"),
        )
        colors = ttk.Style().colors
        width, height = (self.winfo_pixels(points) for points in ("54p", "18p"))
        for row, (kind, description) in enumerate((
            ("state", "State: records start and end time."),
            ("event", "Point event: records one timestamp."),
        ), start=1):
            symbol = tk.Canvas(legend, width=width, height=height, background=colors.bg,
                               borderwidth=0, highlightthickness=0, takefocus=False)
            symbol.grid(row=row, column=0, sticky="w", padx=(0, "8p"), pady="2p")
            middle = height / 2
            if kind == "state":
                left, right = 2, width - 2
                symbol.create_line(left, middle, right, middle, fill=colors.primary, width="2p")
                for end in (left, right):
                    symbol.create_line(end, height / 6, end, height * 5 / 6,
                                       fill=colors.primary, width="1.5p")
            else:
                center, radius = width / 2, height / 3
                symbol.create_oval(center - radius, middle - radius, center + radius,
                                   middle + radius, fill=_EVENT_COLOR, outline="")
            ttk.Label(legend, text=description, wraplength="160p", justify="left").grid(
                row=row, column=1, sticky="w",
            )
        return legend

    def _make_subjects(self):
        section = ttk.LabelFrame(self.content, text="Subjects", style="Section.TLabelframe",
                                 padding="6p")
        section.grid(row=2, column=0, sticky="ew", pady=(0, "5p"))
        self._subjects = section

        self._subject_field = ttk.Frame(section)
        self._subject_field.columnconfigure(1, weight=1)
        ttk.Label(self._subject_field, text="Subject name:").grid(row=0, column=0, padx=(0, "6p"))
        self.subject_name = tk.StringVar(master=self)
        self.subject_entry = ttk.Entry(self._subject_field, textvariable=self.subject_name, width=15)
        self.subject_entry.grid(row=0, column=1, sticky="ew")

        self._picker = ttk.Frame(section)
        self._picker.columnconfigure(1, weight=1)
        ttk.Label(self._picker, text="Available codes:").grid(row=0, column=0, sticky="nw",
                                                           padx=(0, "4p"), pady="2p")
        self.code_picker = CodebookViewport(self._picker, horizontal=True, height="18p")
        self.code_picker.grid(row=0, column=1, sticky="ew")
        self._refresh_subject_choices()

        self._subject_actions = ttk.Frame(section)
        self.clear_subject_button = ttk.Button(self._subject_actions, text="Clear",
                                               command=self.clear_subject)
        self.clear_subject_button.pack(side="left", padx=(0, "4p"))
        self.add_subject_button = ttk.Button(self._subject_actions, text="Add subject",
                                             command=self.record_subject, bootstyle="primary")
        self.add_subject_button.pack(side="left")
        self._subject_hint = ttk.Label(
            section, text="Name a person or role in the recording and select the codes to use for them.",
            justify="left",
        )

    def _make_summaries(self):
        self._summaries = ttk.Frame(self.content)
        self._summaries.grid(row=3, column=0, sticky="ew")
        self._summaries.columnconfigure(0, weight=1, uniform="summaries")
        self.code_table = _DefinitionTable(
            self._summaries, "Defined codes", ("Code", "Items"),
            details=self._code_details, edit=self.edit_code, delete=self.delete_code,
        )
        self.subject_table = _DefinitionTable(
            self._summaries, "Defined subjects", ("Subject", "Codes"),
            details=self._subject_details, edit=self.edit_subject, delete=self.delete_subject,
        )

    def _reflow(self, event):
        self._subject_hint.configure(wraplength=max(1, event.width - self.winfo_pixels("32p")))
        compact = event.width < self.winfo_pixels("568p")
        if compact == self._compact:
            return
        self._compact = compact
        self._definitions.columnconfigure(2, weight=0 if compact else 2)
        self._summaries.columnconfigure(1, weight=int(not compact), uniform="summaries" if not compact else "")
        self.code_table.grid(row=0, column=0, sticky="nsew", padx=0 if compact else (0, "3p"))
        self._subjects.columnconfigure(0, weight=int(compact))
        self._subjects.columnconfigure(1, weight=int(not compact))
        self._subject_field.grid(row=0, column=0, sticky="ew", columnspan=3 if compact else 1)

        if compact:
            self._legend_divider.configure(orient="horizontal")
            self._legend_divider.grid(row=1, column=0, sticky="ew", pady="5p")
            self._legend.grid(row=2, column=0, sticky="w", padx=0)
            self._picker.grid(row=1, column=0, columnspan=3, sticky="ew", padx=0, pady="4p")
            self._subject_actions.grid(row=2, column=0, columnspan=3, sticky="e")
            self._subject_hint.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))
            self.subject_table.grid(row=1, column=0, sticky="nsew", padx=0, pady=("5p", 0))
        else:
            self._legend_divider.configure(orient="vertical")
            self._legend_divider.grid(row=0, column=1, sticky="ns", padx="8p", pady=0)
            self._legend.grid(row=0, column=2, sticky="nw", padx=(0, "6p"))
            self._picker.grid(row=0, column=1, columnspan=1, sticky="ew", padx="8p", pady=0)
            self._subject_actions.grid(row=0, column=2, columnspan=1, sticky="e")
            self._subject_hint.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 0))
            self.subject_table.grid(row=0, column=1, sticky="nsew", padx=("3p", 0), pady=0)

    def add_item(self, name="", kind="", *, focus=True):
        parent = self.behavior_viewport.content
        row = _BehaviorRow(
            ttk.Entry(parent, width=12),
            ttk.Combobox(parent, values=tuple(_TYPE_VALUES), state="readonly", width=13),
            ttk.Button(parent, text="Delete", padding=("4p", "1p"), bootstyle="secondary outline"),
        )
        row.remove.configure(command=lambda: self.remove_item(row))
        row.name.insert(0, name)
        row.kind.set(BEHAVIOR_TYPES.get(kind, ""))
        self._style_type(row.kind)
        row.kind.bind("<<ComboboxSelected>>", lambda event: self._style_type(event.widget))
        for sequence in WHEEL_EVENTS:
            row.kind.bind(sequence, _scroll_over_selector)
        self.behavior_rows.append(row)
        self._grid_item(row, len(self.behavior_rows))
        if focus:
            self.update_idletasks()
            row.name.focus_set()

    @staticmethod
    def _grid_item(row, index):
        for column, control in enumerate(row):
            control.grid(row=index, column=column, sticky="ew", padx=2, pady=1)

    @staticmethod
    def _style_type(box):
        kind = _TYPE_VALUES.get(box.get())
        box.configure(style=_TYPE_STYLES[kind][0] if kind else "TCombobox")

    def remove_item(self, row):
        index = self.behavior_rows.index(row)
        self.behavior_rows.pop(index)
        for control in row:
            control.destroy()
        for position, following in enumerate(self.behavior_rows[index:], start=index + 1):
            self._grid_item(following, position)
        focus = self.add_item_button
        if self.behavior_rows:
            focus = self.behavior_rows[min(index, len(self.behavior_rows) - 1)].name
        focus.focus_set()

    def has_unfinished_code(self):
        return bool(self._editing_code is not None or self.code_name.get() or self.behavior_rows)

    def has_unfinished_subject(self):
        return bool(self._editing_subject is not None or self.subject_name.get() or self.selected_codes())

    def has_input(self):
        return bool(self.draft.codes or self.draft.subjects
                    or self.has_unfinished_code() or self.has_unfinished_subject())

    def record_code(self):
        original = self._editing_code
        rows = [(row.name.get(), _TYPE_VALUES.get(row.kind.get(), "")) for row in self.behavior_rows]
        try:
            name = self.draft.record_code(self.code_name.get(), rows, original=original)
        except ValueError as error:
            messagebox.showerror("Cannot record code", str(error), parent=self)
            return
        self._refresh_codes(select=name)
        self._refresh_subject_choices(name if code == original else code for code in self.selected_codes())
        self._refresh_subjects()
        self.clear_code()

    def _reset_code(self):
        for row in self.behavior_rows:
            for control in row:
                control.destroy()
        self.behavior_rows.clear()
        self.code_name.set("")
        self._editing_code = None
        self.record_code_button.configure(text="Record code")
        self.clear_code_button.configure(text="Clear")

    def clear_code(self):
        self._reset_code()
        self.code_entry.focus_set()

    def edit_code(self, name):
        if self._editing_code == name:
            self.code_entry.focus_set()
            return
        if self.has_unfinished_code() and not self._confirm_replace("code definition"):
            return
        self._reset_code()
        self._editing_code = name
        self.code_name.set(name)
        for behavior in self.draft.codes[name]:
            self.add_item(behavior.name, behavior.kind, focus=False)
        self.behavior_viewport.view("moveto", 0)
        self.record_code_button.configure(text="Update code")
        self.clear_code_button.configure(text="Cancel edit")
        self.code_entry.focus_set()

    def delete_code(self, name):
        try:
            self.draft.validate_code_deletion(name)
            if name == self._editing_code:
                raise ValueError("Update the code or cancel its edit before deleting it.")
            if name in self.selected_codes():
                raise ValueError("Clear this code from the unfinished subject selection before deleting it.")
        except ValueError as error:
            messagebox.showerror("Cannot delete code", str(error), parent=self)
            return
        if self._confirm_delete("code", name):
            self.draft.delete_code(name)
            self._refresh_codes()
            self._refresh_subject_choices(self.selected_codes())

    def _refresh_codes(self, select=None):
        rows = ((name, ", ".join(_behavior_text(behavior) for behavior in items))
                for name, items in self.draft.codes.items())
        self.code_table.populate(rows, select)

    def selected_codes(self):
        return tuple(code for code, checked in self.subject_choices.items() if checked.get())

    def _refresh_subject_choices(self, selected=()):
        selected = set(selected)
        parent = self.code_picker.content
        for widget in parent.winfo_children():
            widget.destroy()
        self.subject_choices.clear()
        for name in self.draft.codes:
            checked = tk.BooleanVar(master=self, value=name in selected)
            self.subject_choices[name] = checked
            ttk.Checkbutton(parent, text=name, variable=checked).pack(side="left", padx=(0, "5p"), pady=2)
        if not self.subject_choices:
            ttk.Label(parent, text="No codes recorded").pack(side="left", pady=2)

    def record_subject(self):
        try:
            name = self.draft.record_subject(self.subject_name.get(), self.selected_codes(),
                                             original=self._editing_subject)
        except ValueError as error:
            messagebox.showerror("Cannot record subject", str(error), parent=self)
            return
        self._refresh_subjects(select=name)
        self.clear_subject()

    def clear_subject(self):
        self.subject_name.set("")
        for checked in self.subject_choices.values():
            checked.set(False)
        self._editing_subject = None
        self.add_subject_button.configure(text="Add subject")
        self.clear_subject_button.configure(text="Clear")
        self.subject_entry.focus_set()

    def edit_subject(self, name):
        if self._editing_subject == name:
            self.subject_entry.focus_set()
            return
        if self.has_unfinished_subject() and not self._confirm_replace("subject assignment"):
            return
        self._editing_subject = name
        self.subject_name.set(name)
        codes = self.draft.subjects[name]
        for code, checked in self.subject_choices.items():
            checked.set(code in codes)
        self.add_subject_button.configure(text="Update subject")
        self.clear_subject_button.configure(text="Cancel edit")
        self.subject_entry.focus_set()

    def delete_subject(self, name):
        if name == self._editing_subject:
            messagebox.showerror("Cannot delete subject", "Update the subject or cancel its edit before deleting it.",
                                 parent=self)
            return
        if self._confirm_delete("subject", name):
            self.draft.delete_subject(name)
            self._refresh_subjects()

    def _refresh_subjects(self, select=None):
        self.subject_table.populate(((name, ", ".join(codes)) for name, codes in self.draft.subjects.items()), select)

    def _confirm_replace(self, kind):
        return messagebox.askokcancel(
            "Replace unfinished input",
            f"Opening this entry will replace the unfinished {kind}. Continue?",
            parent=self, default="cancel",
        )

    def _confirm_delete(self, kind, name):
        return messagebox.askokcancel(
            f"Delete {kind}", f"Delete {name!r} from this draft?", parent=self, default="cancel",
        )

    def _code_details(self, name):
        self._show_details("Code details", name, (_behavior_text(item) for item in self.draft.codes[name]))

    def _subject_details(self, name):
        self._show_details("Subject details", name, self.draft.subjects[name])

    def _show_details(self, title, name, lines):
        dialog = tk.Toplevel(self)
        dialog.title(title)
        dialog.transient(self.winfo_toplevel())
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)
        text = ttk.Text(dialog, wrap="word", width=52, height=12)
        text.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        bar = ttk.Scrollbar(dialog, orient="vertical", command=text.yview)
        bar.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=8)
        text.configure(yscrollcommand=bar.set)
        text.insert("1.0", "\n".join((name, "", *lines)))
        text.configure(state="disabled")
        close = ttk.Button(dialog, text="Close", command=dialog.destroy)
        close.grid(row=1, column=0, columnspan=2, sticky="e", padx=8, pady=(0, 8))
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        close.focus_set()


def _behavior_text(behavior):
    return f"{behavior.name} ({BEHAVIOR_TYPES[behavior.kind]})"


def _scroll_over_selector(event):
    scroll_editor(event)
    return "break"


class _DefinitionTable(ttk.LabelFrame):
    def __init__(self, parent, title, headings, *, details, edit, delete):
        super().__init__(parent, text=title, style="Section.TLabelframe", padding="5p")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(self, columns=("name", "summary"), show="headings", selectmode="browse",
                                 height=3, style="Codebook.Treeview")
        self.tree.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=bar.set)
        for column, title, width in zip(("name", "summary"), headings, ("100p", "135p")):
            self.tree.heading(column, text=title, anchor="w")
            self.tree.column(column, width=self.winfo_pixels(width), minwidth=self.winfo_pixels("28p"),
                             stretch=column == "summary")
        self.tree.bind("<<TreeviewSelect>>", self._update_actions)
        self.tree.bind("<Return>", lambda _event: self._apply(details))

        actions = ttk.Frame(self)
        actions.grid(row=1, column=0, columnspan=2, sticky="e", pady=(3, 0))
        self.buttons = []
        for label, command in (("Details", details), ("Edit", edit), ("Delete", delete)):
            button = ttk.Button(actions, text=label, command=lambda action=command: self._apply(action))
            button.pack(side="left", padx=(3, 0))
            self.buttons.append(button)
        self._update_actions()

    def _apply(self, command):
        selection = self.tree.selection()
        if selection:
            command(selection[0])

    def _update_actions(self, _event=None):
        state = "!disabled" if self.tree.selection() else "disabled"
        for button in self.buttons:
            button.state([state])

    def populate(self, rows, select=None):
        selected = self.tree.selection()
        if select is None and selected:
            select = selected[0]
        self.tree.delete(*self.tree.get_children())
        for name, summary in rows:
            self.tree.insert("", "end", iid=name, values=(name, summary))
        if select is not None and self.tree.exists(select):
            self.tree.selection_set(select)
            self.tree.focus(select)
            self.tree.see(select)
        self._update_actions()
