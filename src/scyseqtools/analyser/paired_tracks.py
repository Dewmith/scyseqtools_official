"""Source and Target controls for analyses within each recording."""

import tkinter

import Pmw
import ttkbootstrap as ttk

from scyseqtools.analyser.kappa import common_codes_by_site
from scyseqtools.analyser.resultpanel import ExportFooter


def default_site_pair(sites):
    """Return the preferred source and target pair for the current sites."""
    if "Aidant" in sites and "Patient" in sites:
        return "Aidant", "Patient"
    if len(sites) >= 2:
        return sites[0], sites[1]
    if sites:
        return sites[0], ""
    return "", ""


class PairedTrackTool:
    """Share dependent track selectors and export controls between paired tabs."""

    def __init__(self, parent, *, title, description, compute_text, command):
        self.parent = parent
        self.title = title
        self.selected_files = []
        self.gdata = {}
        self.metadata = {}
        self.source_dir = None
        self.codes_by_site = {}

        self.tab = parent.notebook.add(title)
        ttk.Label(self.tab, text=description).grid(column=0, row=0, sticky="w", pady=(2, 8))

        self.select_frame = ttk.Frame(self.tab)
        self.select_frame.grid(column=0, row=1, sticky="w")
        self.source_site, self.source_code = self._add_track_selector(self.select_frame, "Source", 0)
        self.target_site, self.target_code = self._add_track_selector(self.select_frame, "Target", 1)

        self.status = ttk.Label(self.tab)
        self.status.grid(column=0, row=2, sticky="w", pady=(6, 0))
        self.launch_button = ttk.Button(
            self.tab, text=compute_text, command=command, bootstyle="primary",
        )
        self.launch_button.grid(column=0, row=3, sticky="w", pady=(6, 0))
        self.tab.rowconfigure(4, weight=1)
        self.footer = ExportFooter(self.tab)
        self.footer.grid(column=0, row=5, sticky="w", pady=(6, 0))

    def _add_track_selector(self, parent, role, column):
        panel = ttk.LabelFrame(parent, text=role, style="Section.TLabelframe", padding=8)
        panel.grid(column=column, row=0, padx=(0, 8), sticky="nw")
        site, code = (
            Pmw.ScrolledListBox(panel, labelpos="nw", label_text=label, items=[],
                               listbox_height=4, listbox_width=17,
                               listbox_relief="flat", listbox_highlightthickness=1,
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
        """Update selectable sites and codes after files are loaded."""
        self.selected_files = state["files"]
        self.gdata = state["data"]
        self.metadata = state.get("metadata", {})
        self.source_dir = state.get("source_dir")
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

    def _input_error(self):
        source = self._selected_value(self.source_site)
        target = self._selected_value(self.target_site)
        if not self.selected_files:
            return "Load at least one recording."
        if len(self.codes_by_site) < 2:
            return f"{self.title} requires two sites with codes in every loaded recording."
        if not all(self._selected_value(choice) for choice in
                   (self.source_site, self.source_code, self.target_site, self.target_code)):
            return "Choose a site and code for Source and Target."
        if source == target:
            return "Choose different sites for Source and Target."
        return ""

    def _update_launch_state(self):
        message = self._input_error()
        self.status.configure(text=message)
        self.launch_button.configure(state=tkinter.DISABLED if message else tkinter.NORMAL)
