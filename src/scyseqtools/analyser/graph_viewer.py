"""Embed Matplotlib figures in Tkinter and export them as SVG reports."""

from dataclasses import dataclass
from functools import partial
from html import escape
from pathlib import Path
from tkinter import filedialog
from urllib.parse import quote

import ttkbootstrap as ttk

from matplotlib import rc_context
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from scyseqtools.analyser.output_files import SaveDestination, output_path, write_lines, write_outputs
from scyseqtools.analyser.reports import report_start


def _svg_path(destination):
    path = Path(destination)
    if path.suffix.lower() != ".svg":
        raise ValueError("Choose a filename ending in .svg.")
    return path


def _write_svg(path, *, figure, title, description):
    with path.open("wb") as stream, rc_context({"svg.fonttype": "path"}):
        figure.savefig(
            stream, format="svg", bbox_inches="tight",
            metadata={"Title": title, "Description": description,
                      "Creator": "ScySeqTools Analyser"},
        )


def save_svg(figure, destination, *, title, description, replace=True):
    """Save the displayed limits as a standalone SVG."""
    path = _svg_path(destination)
    write = partial(_write_svg, figure=figure, title=title, description=description)
    write_outputs([(SaveDestination(path, replace=replace), write)])


def choose_graph_file(parent, initialdir, report):
    return filedialog.asksaveasfilename(
        parent=parent, title="Export graph as SVG", initialdir=str(initialdir),
        initialfile=report.filename, defaultextension=".svg",
        filetypes=[("SVG vector graphic", "*.svg")], confirmoverwrite=False,
    )


@dataclass(frozen=True)
class GraphReport:
    figure: Figure
    title: str
    description: str
    filename: str

    def output_groups(self, destination):
        chosen = _svg_path(destination)
        svg_path = output_path(chosen.parent, chosen.name)
        return ((svg_path, svg_path.with_suffix(".html")),)

    def write(self, _folder, *, destinations):
        svg, report = destinations
        write_svg = partial(_write_svg, figure=self.figure, title=self.title, description=self.description)
        write_report = partial(write_lines, lines=self._html(svg.path.name), newline="")
        write_outputs([(svg, write_svg), (report, write_report)])

    def _html(self, svg_name):
        yield from report_start(self.title)
        description = escape(self.description)
        image = quote(svg_name, safe="")
        yield f'<section><p>{description}</p><img src="{image}" alt="{description}"></section>'
        yield '</main></html>'


class _GraphToolbar(NavigationToolbar2Tk):
    toolitems = tuple(
        item for item in NavigationToolbar2Tk.toolitems
        if item[0] in ("Home", "Back", "Forward", "Pan", "Zoom")
    )


class _GraphCanvas(FigureCanvasTkAgg):
    def __init__(self, figure, master, *, paired):
        self._default_dpi = figure.dpi
        self._track_labels = ()
        if paired:
            axes = figure.axes[0]
            self._track_labels = ((axes.xaxis.label, axes.get_xlabel(), "Track 1"),
                                  (axes.yaxis.label, axes.get_ylabel(), "Track 2"))
        super().__init__(figure, master=master)

    def resize(self, event):
        # Scale the decorations with the viewport when the track controls
        # leave a short canvas. The figure still fills the available pixels.
        scale = min(self.device_pixel_ratio, event.height / 180)
        dpi = max(1, self._default_dpi * scale)
        if self._track_labels:
            renderer = self.get_renderer()
            pixel_scale = dpi / renderer.dpi
            width = event.width
            legend = self.figure.axes[0].get_legend()
            if legend is not None:
                width -= legend.get_window_extent(renderer).width * pixel_scale
            dimensions = (width, event.height)
            for (label, full_text, compact_text), available in zip(self._track_labels, dimensions):
                length, _, _ = renderer.get_text_width_height_descent(
                    full_text, label.get_fontproperties(), ismath=False,
                )
                fits = length * pixel_scale <= 0.9 * available
                label.set_text(full_text if fits else compact_text)
        self.figure.set_dpi(dpi)
        super().resize(event)


class GraphViewer(ttk.Frame):
    def __init__(self, parent, figure, toolbar_area, *, paired=False):
        super().__init__(parent)
        self.canvas = None
        self.toolbar = None

        try:
            self.canvas = _GraphCanvas(figure, master=self, paired=paired)
            self.toolbar = _GraphToolbar(self.canvas, toolbar_area, pack_toolbar=False)
            self.toolbar.pack(fill="x")
            self.canvas.get_tk_widget().pack(fill="both", expand=True)
            self.canvas.draw()
        except Exception:
            self.destroy()
            raise

    def destroy(self):
        if self.canvas is not None:
            # As with Matplotlib's Tk manager, cancel a resize redraw before destroying its canvas.
            idle_draw = getattr(self.canvas, "_idle_draw_id", None)
            if idle_draw is not None:
                self.canvas.get_tk_widget().after_cancel(idle_draw)
        if self.toolbar is not None and self.toolbar.winfo_exists():
            self.toolbar.destroy()
        super().destroy()
        self.canvas = None
        self.toolbar = None
