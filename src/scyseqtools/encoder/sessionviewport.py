"""Keep the detached playback and coding controls readable at different sizes."""

import tkinter as tk
from tkinter import font

from PIL import Image, ImageDraw, ImageTk
import ttkbootstrap as ttk


class SessionViewport(tk.Canvas):
    """Use the same form as a grid when docked and a scrollable window when detached."""

    def __init__(self, panel, style_prefix):
        super().__init__(panel, width=1, height=1, borderwidth=0, highlightthickness=0)
        self._style_prefix = style_prefix
        self._body = None
        self._item = self._fit_job = None
        self._client_size = self._scroll_size = None
        self._appearance = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self._horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.xview)
        self._vertical = ttk.Scrollbar(panel, orient="vertical", command=self.yview)
        self._horizontal.grid(row=2, column=0, sticky="ew")
        self._vertical.grid(row=1, column=1, sticky="ns")
        self._horizontal.grid_remove()
        self._vertical.grid_remove()
        self.configure(xscrollcommand=self._horizontal.set, yscrollcommand=self._vertical.set)

        self.bind("<Configure>", self._schedule_fit)
        panel.bind("<Configure>", self._panel_configured, add="+")
        panel.bind("<FocusIn>", self._reveal_focus, add="+")
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            panel.bind(event, self._wheel_scroll, add="+")

    def set_content(self, widget):
        self._body = widget
        self.configure(background=widget.cget("background"))
        widget.grid(row=0, column=0, sticky="nsew")
        self.grid(row=1, column=0, sticky="nsew")
        self.set_detached(self.master.winfo_toplevel() is self.master)

    def set_detached(self, detached):
        if self._body is None or detached == (self._item is not None):
            return
        if detached:
            self._show_scrollable()
        else:
            self._cancel_fit()
            self.delete(self._item)
            self._item = None
            self._appearance.set_scale(1)
            self._set_scrollbars(False, False)
            self._body.grid()

    def _show_scrollable(self):
        # Measure the original grid before replacing it with the canvas window.
        self.update_idletasks()
        panel = self.master
        body_width = self._body.winfo_reqwidth()
        body_height = self._body.winfo_reqheight()
        self._compact_size = panel.winfo_reqwidth(), panel.winfo_reqheight()
        header_height = self._compact_size[1] - body_height
        back_button = panel.back_button
        if self._appearance is None:
            self._appearance = _PanelAppearance(
                panel.master.style, self._style_prefix, back_button, self._body,
            )

        # Large codebooks can start within the screen and scroll at their compact size.
        self.configure(
            width=min(body_width, panel.winfo_screenwidth() * 9 // 10),
            height=max(1, min(body_height, panel.winfo_screenheight() * 9 // 10 - header_height)),
        )
        # Leave enough space for the back button and scroll controls at the minimum size.
        padx = _pixel_distances(back_button, back_button.grid_info()["padx"])
        self.tk.call(
            "wm", "minsize", panel,
            back_button.winfo_reqwidth() + padx[0] + padx[-1],
            header_height + back_button.winfo_reqheight() + self._horizontal.winfo_reqheight(),
        )
        self._body.grid_remove()
        self._item = self.create_window(0, 0, window=self._body, anchor="nw")
        self._client_size = self._scroll_size = None
        self._schedule_fit()

    def _panel_configured(self, event):
        if event.widget is self.master:
            self._schedule_fit()

    def _schedule_fit(self, event=None):
        if self._item is not None and self._fit_job is None:
            self._fit_job = self.after_idle(self._fit)

    def _fit(self):
        try:
            panel = self.master
            size = panel.winfo_width(), panel.winfo_height()
            width, height = size
            if size != self._client_size:
                self._client_size = size
                base_width, base_height = self._compact_size
                quarters = min(12, 4 * width // base_width, 4 * height // base_height)
                self._set_scale(max(4, quarters) / 4)

            # Font rounding and fixed theme borders can affect the actual fit.
            while True:
                available_height = max(1, height - panel.grid_bbox(0, 0)[3])
                body_width = self._body.winfo_reqwidth()
                body_height = self._body.winfo_reqheight()
                if self._appearance.scale == 1 or (
                    body_width <= width and body_height <= available_height
                ):
                    break
                self._set_scale(self._appearance.scale - 0.25)

            horizontal = body_width > width
            vertical = body_height > available_height
            vertical_width = self._vertical.winfo_reqwidth()
            horizontal_height = self._horizontal.winfo_reqheight()
            if vertical:
                horizontal = horizontal or body_width > width - vertical_width
            if horizontal:
                vertical = vertical or body_height > available_height - horizontal_height
            self._set_scrollbars(horizontal, vertical)

            content_size = (
                max(body_width, width - vertical * vertical_width),
                max(body_height, available_height - horizontal * horizontal_height),
            )
            if content_size != self._scroll_size:
                self._scroll_size = content_size
                self.itemconfigure(self._item, width=content_size[0], height=content_size[1])
                self.configure(scrollregion=(0, 0, *content_size))
        finally:
            self._fit_job = None
        if size != (panel.winfo_width(), panel.winfo_height()):
            self._schedule_fit()

    def _set_scale(self, scale):
        if scale != self._appearance.scale:
            self._appearance.set_scale(scale)
            # Let nested grids publish their new requested sizes before checking fit.
            self.update_idletasks()

    def _set_scrollbars(self, horizontal, vertical):
        for visible, bar, move in (
            (horizontal, self._horizontal, self.xview_moveto),
            (vertical, self._vertical, self.yview_moveto),
        ):
            if visible and not bar.winfo_manager():
                bar.grid()
            elif not visible and bar.winfo_manager():
                bar.grid_remove()
                move(0)

    def _reveal_focus(self, event):
        widget = event.widget
        if self._item is None or widget is not self.focus_get():
            return
        parent = widget.master
        while parent is not None and parent is not self._body:
            parent = parent.master
        if parent is None:
            return

        body = self._body
        for position, length, start, viewport, extent, move in (
            (widget.winfo_rootx() - body.winfo_rootx(), widget.winfo_width(),
             self.canvasx(0), self.winfo_width(), body.winfo_width(), self.xview_moveto),
            (widget.winfo_rooty() - body.winfo_rooty(), widget.winfo_height(),
             self.canvasy(0), self.winfo_height(), body.winfo_height(), self.yview_moveto),
        ):
            end = position + min(length, viewport)
            if position < start:
                move(position / extent)
            elif end > start + viewport:
                move((end - viewport) / extent)

    def _wheel_scroll(self, event):
        if self._item is None:
            return
        if event.state & 1:  # Shift scrolls horizontally.
            bar, scroll = self._horizontal, self.xview_scroll
        else:
            bar, scroll = self._vertical, self.yview_scroll
        if bar.winfo_manager():
            direction = -1 if event.num == 4 or event.delta > 0 else 1
            scroll(direction, "units")
            return "break"

    def _cancel_fit(self):
        if self._fit_job is not None:
            self.after_cancel(self._fit_job)
            self._fit_job = None

    def destroy(self):
        self._cancel_fit()
        super().destroy()
        self._appearance = None


def _widget_tree(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _widget_tree(child)


def _pixel_distances(widget, padding):
    if isinstance(padding, int):
        return (padding,)
    return tuple(widget.winfo_pixels(value) for value in widget.tk.splitlist(padding))


class _PanelAppearance:
    """Scale local copies of the theme's fonts and the form's existing padding."""

    def __init__(self, theme, prefix, back_button, body):
        self.scale = 1
        self._fonts = {}
        self._widgets = []
        self._grid_padding = []
        self._indicators = []
        derived_styles = set()

        for widget in (back_button, *_widget_tree(body)):
            keys = widget.keys()
            widget_class = widget.winfo_class()
            base_style = (widget.cget("style") or widget_class) if "style" in keys else None
            original = {}
            enlarged = {}
            if widget_class in ("TButton", "TLabelframe"):
                style = f"{prefix}.{base_style}"
                if style not in derived_styles:
                    caption = ".Label" if widget_class == "TLabelframe" else ""
                    original_font = theme.lookup(base_style + caption, "font", default="TkDefaultFont")
                    theme.configure(style + caption, font=self._copy_font(widget, original_font))
                    derived_styles.add(style)
                original["style"] = widget.cget("style")
                enlarged["style"] = style
            elif "font" in keys:
                original["font"] = widget.cget("font")
                original_font = original["font"] or theme.lookup(
                    base_style, "font", default="TkDefaultFont",
                )
                enlarged["font"] = self._copy_font(widget, original_font)
                if widget_class == "Checkbutton":
                    self._indicators.append(_CheckIndicator(widget, enlarged["font"], theme.colors))

            padding = {}
            for option in ("padding", "padx", "pady"):
                if option in keys:
                    value = widget.cget(option)
                    distance = value
                    if not distance and option == "padding" and base_style:
                        distance = theme.lookup(base_style, "padding")
                    if distance:
                        original[option] = value
                        padding[option] = _pixel_distances(widget, distance)
            if original:
                self._widgets.append((widget, original, enlarged, padding))

            if widget is not body and widget.winfo_manager() == "grid":
                grid = widget.grid_info()
                original_padding = {key: grid[key] for key in ("padx", "pady") if grid[key]}
                pixels = {key: _pixel_distances(widget, value) for key, value in original_padding.items()}
                if pixels:
                    self._grid_padding.append((widget, original_padding, pixels))

    def _copy_font(self, widget, original):
        key = str(original)
        if key not in self._fonts:
            copied = font.Font(root=widget, font=original)
            self._fonts[key] = copied, copied.cget("size")
        return self._fonts[key][0]

    def set_scale(self, scale):
        if scale == self.scale:
            return
        self.scale = scale
        for face, size in self._fonts.values():
            face.configure(size=round(size * scale))
        for widget, original, enlarged, padding in self._widgets:
            options = original if scale == 1 else {**enlarged, **self._scale_padding(padding)}
            widget.configure(**options)
        for widget, original, padding in self._grid_padding:
            widget.grid_configure(**(original if scale == 1 else self._scale_padding(padding)))
        for indicator in self._indicators:
            indicator.set_enlarged(scale > 1)

    def _scale_padding(self, options):
        return {
            key: tuple(round(value * self.scale) for value in distances)
            for key, distances in options.items()
        }


class _CheckIndicator:
    """Use a larger indicator with the existing checkbutton and its selection variable."""

    def __init__(self, widget, face, colors):
        self.widget = widget
        self.face = face
        self.colors = colors
        self._images = ()
        self._size = None
        self._original = {
            option: widget.cget(option) for option in (
                "indicatoron", "compound", "image", "selectimage", "selectcolor", "offrelief", "relief",
            )
        }

    def set_enlarged(self, enlarged):
        if not enlarged:
            self.widget.configure(**self._original)
            self._images = ()
            self._size = None
            return

        size = round(self.face.metrics("linespace") * 0.75)
        if size == self._size:
            return
        unchecked = Image.new("RGBA", (36, 36))
        ImageDraw.Draw(unchecked).rounded_rectangle(
            (1, 1, 34, 34), radius=3, fill=self.colors.inputbg, outline=self.colors.inputfg, width=3,
        )
        checked = Image.new("RGBA", (36, 36))
        draw = ImageDraw.Draw(checked)
        draw.rounded_rectangle((1, 1, 34, 34), radius=3, fill=self.colors.primary)
        draw.line(((8, 18), (15, 25), (28, 11)), fill=self.colors.selectfg, width=4, joint="curve")
        self._images = tuple(
            ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS), master=self.widget)
            for image in (unchecked, checked)
        )
        self._size = size
        self.widget.configure(
            indicatoron=False, compound="left", image=self._images[0], selectimage=self._images[1],
            selectcolor="", offrelief="flat", relief="flat",
        )
