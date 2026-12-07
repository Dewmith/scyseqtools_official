"""Choose where to open a recording and show progress while copying it."""

from functools import partial
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from tkinter import messagebox, simpledialog

import ttkbootstrap as ttk

from scyseqtools.encoder.media_import import MediaImportCancelled, import_media


class MediaPlacementDialog(simpledialog.Dialog):
    def __init__(self, parent, filename, destination, mapped_folder):
        self.filename = Path(filename).name
        self.destination = destination
        self.mapped_folder = mapped_folder
        super().__init__(parent, "Open recording")

    def body(self, parent):
        if self.destination is None:
            summary = "Choose a participant and session in Information to make a project copy."
        else:
            summary = f"Copy {self.filename} into this session?\n\n{self.destination}"
        if self.mapped_folder is not None:
            summary += f"\n\nThis recording is in {self.mapped_folder.parent.name} / {self.mapped_folder.name}."
        ttk.Label(parent, text=summary, justify="left", wraplength=460).pack(padx=12, pady=6)

    def buttonbox(self):
        buttons = ttk.Frame(self)
        buttons.pack(padx=12, pady=(0, 12))
        if self.destination is None:
            choices = [("Choose session", "select")]
        else:
            choices = [("Copy to session", "copy")]
        if self.mapped_folder is not None:
            choices.append(("Use file’s session", "mapped"))
        choices.extend((("Use standalone", "standalone"), ("Cancel", None)))
        for label, choice in choices:
            ttk.Button(buttons, text=label, command=partial(self._choose, choice)).pack(side="left", padx=3)
        self.bind("<Escape>", self.cancel)

    def _choose(self, choice):
        self.result = choice
        self.cancel()


class MediaImportDialog(simpledialog.Dialog):
    def __init__(self, parent, project, selection, filename):
        self.error = None
        self._cancelled = Event()
        self._messages = Queue()
        self._replies = Queue()
        self._progress = None
        self._poll_job = None
        self._copy_recording = partial(import_media, project, selection, filename,
                                       cancelled=self._cancelled, confirm_name=self._confirm_name,
                                       progress=self._update_progress)
        super().__init__(parent, "Copy recording")

    def body(self, parent):
        self.status = ttk.Label(parent, text="Checking session media…", width=40)
        self.status.pack(anchor="w", padx=12, pady=(6, 4))
        self.bar = ttk.Progressbar(parent, mode="determinate")
        self.bar.pack(fill="x", padx=12, pady=(0, 6))
        self.bind("<Destroy>", self._destroyed, add="+")

    def buttonbox(self):
        self.cancel_button = ttk.Button(self, text="Cancel", command=self.cancel)
        self.cancel_button.pack(pady=(0, 12))
        self.bind("<Escape>", self.cancel)

    def grab_set(self):
        # Start once the modal window is visible, even for an immediate reuse.
        super().grab_set()
        self._poll_job = self.after(0, self._start)

    def _start(self):
        self._poll_job = None
        Thread(target=self._copy, name="ScySeqTools media copy").start()
        self._poll()

    def _copy(self):
        # The worker communicates through queues and never calls Tk.
        try:
            path = self._copy_recording()
        except MediaImportCancelled:
            self._messages.put(("complete", None))
        except Exception as error:
            self._messages.put(("error", error))
        else:
            self._messages.put(("complete", path))

    def _confirm_name(self, path):
        self._messages.put(("confirm", path))
        while not self._cancelled.is_set():
            try:
                return self._replies.get(timeout=0.1)
            except Empty:
                continue
        return False

    def _update_progress(self, copied, total):
        self._progress = copied, total

    def _poll(self):
        self._poll_job = None
        progress = self._progress
        if progress is not None and not self._cancelled.is_set():
            copied, total = progress
            self.status.configure(text="Copying the recording…")
            self.bar.configure(maximum=max(total, 1), value=copied)
        try:
            kind, value = self._messages.get_nowait()
        except Empty:
            pass
        else:
            if kind == "confirm":
                allowed = not self._cancelled.is_set() and messagebox.askokcancel(
                    "Keep both recordings",
                    f"A different recording already uses that name. Save the new copy as {value.name}?",
                    default="cancel", parent=self,
                )
                self._replies.put(allowed)
            else:
                if not self._cancelled.is_set():
                    if kind == "error":
                        self.error = value
                    else:
                        self.result = value
                super().cancel()
                return
        if self.winfo_exists():
            self._poll_job = self.after(40, self._poll)

    def cancel(self, event=None):
        self._cancelled.set()
        self.status.configure(text="Cancelling…")
        self.cancel_button.state(["disabled"])

    def _destroyed(self, event):
        if event.widget is self:
            self._cancelled.set()
            if self._poll_job is not None:
                self.after_cancel(self._poll_job)
                self._poll_job = None
