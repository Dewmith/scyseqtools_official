"""Scrollable regions for the codebook editor and its editable rows."""

import tkinter as tk

import ttkbootstrap as ttk


WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")


class CodebookViewport(ttk.Frame):
    """Keep Tk controls in a bounded canvas and show a scrollbar on overflow."""

    def __init__(self, parent, *, width=1, height=1, horizontal=False):
        super().__init__(parent)
        self.horizontal = horizontal
        self._minimum_height = self.winfo_pixels(height)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(
            self, width=width, height=height, highlightthickness=0, borderwidth=0,
            background=ttk.Style().colors.bg, takefocus=False,
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.content = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window(0, 0, window=self.content, anchor="nw")
        self.view = self.canvas.xview if horizontal else self.canvas.yview
        self._bar = ttk.Scrollbar(
            self, orient="horizontal" if horizontal else "vertical", command=self.view,
        )
        if horizontal:
            self._bar.grid(row=1, column=0, sticky="ew")
            self.canvas.configure(xscrollcommand=self._bar.set)
        else:
            self._bar.grid(row=0, column=1, sticky="ns")
            self.canvas.configure(yscrollcommand=self._bar.set)
        self._bar.grid_remove()
        self.canvas.bind("<Configure>", self._fit)
        self.content.bind("<Configure>", self._fit)

    def _fit(self, _event):
        if self.horizontal:
            width = self.content.winfo_reqwidth()
            height = max(self._minimum_height, self.content.winfo_reqheight())
            if self.canvas.winfo_pixels(self.canvas.cget("height")) != height:
                self.canvas.configure(height=height)
            overflow = width > self.canvas.winfo_width()
        else:
            width = self.canvas.winfo_width()
            height = self.content.winfo_reqheight()
            self.canvas.itemconfigure(self._window, width=width)
            overflow = height > self.canvas.winfo_height()
        self.canvas.configure(scrollregion=(0, 0, width, height))
        if overflow:
            self._bar.grid()
        else:
            self._bar.grid_remove()
            self.view("moveto", 0)

    def scroll(self, units):
        first, last = self.view()
        if (units < 0 and first > 0) or (units > 0 and last < 1):
            self.view("scroll", units, "units")
            return True
        return False

    def reveal(self, widget):
        """Bring a keyboard-focused control into the visible part of this canvas."""
        if self.horizontal:
            start = widget.winfo_rootx() - self.content.winfo_rootx()
            size = widget.winfo_width()
            visible = self.canvas.winfo_width()
            extent = self.content.winfo_width()
        else:
            start = widget.winfo_rooty() - self.content.winfo_rooty()
            size = widget.winfo_height()
            visible = self.canvas.winfo_height()
            extent = self.content.winfo_height()
        offset = round(self.view()[0] * extent)
        end = start + min(size, visible)
        if start < offset or end > offset + visible:
            self.view("moveto", max(0, start if start < offset else end - visible) / max(1, extent))
            return True
        return False


def _viewports(widget):
    while isinstance(widget, tk.Misc):
        if isinstance(widget, CodebookViewport):
            yield widget
        widget = widget.master


def reveal_editor_focus(event):
    widget = event.widget
    for viewport in _viewports(widget):
        if viewport.reveal(widget):
            viewport.update_idletasks()


def scroll_editor(event):
    widget = event.widget
    if not isinstance(widget, tk.Misc) or widget.winfo_class() in ("Listbox", "Text", "Treeview"):
        return
    steps = max(1, abs(event.delta) // 120)
    if event.num == 4 or event.delta > 0:
        steps = -steps
    for viewport in _viewports(widget):
        if viewport.scroll(steps):
            return "break"
