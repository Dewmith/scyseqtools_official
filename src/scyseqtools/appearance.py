"""Desktop styles shared by the Encoder and Analyser."""

from tkinter import font

import ttkbootstrap as ttk


class ApplicationWindow(ttk.App):
    """Start a themed Tk interpreter for one desktop application."""

    def __init__(self):
        super().__init__(title="scyseqtools", theme="bootstrap-light",
                         iconphoto=None, high_dpi=False)
        colors = self.style.colors
        family = font.nametofont("TkDefaultFont", root=self).actual("family")
        self.style.configure("Title.TLabel", font=(family, 24, "bold"))
        self.style.configure("Section.TLabel", font=(family, 11, "bold"))
        self.style.configure("Section.TLabelframe.Label", font=(family, 10, "bold"))

        # Classic Tk and Pmw widgets use these defaults. Explicit widget colors
        # still take precedence, including the Encoder's configurable panels.
        for option, color in (
            ("background", colors.bg),
            ("foreground", colors.fg),
            ("activeBackground", colors.active),
            ("activeForeground", colors.fg),
            ("highlightBackground", colors.bg),
            ("highlightColor", colors.primary),
        ):
            self.option_add(f"*{option}", color, "widgetDefault")
        for widget in ("Listbox", "Text", "Entry"):
            for option, color in (
                ("background", colors.inputbg),
                ("foreground", colors.inputfg),
                ("selectBackground", colors.selectbg),
                ("selectForeground", colors.selectfg),
            ):
                self.option_add(f"*{widget}.{option}", color, "widgetDefault")
