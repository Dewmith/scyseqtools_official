"""
Main application module

.. todo:: All the "print" should be moved to some logging process...

We need doc
"""

from pathlib import Path
# import json
#import time

import tkinter
from tkinter import filedialog
import tkinter.messagebox
import tkinter.simpledialog

# tk colors : https://www.tcl.tk/man/tcl/TkCmd/colors.html

# from datetime import datetime # datetime.now().strftime('%c')

import ttkbootstrap as ttk

from scyseqtools.appearance import ApplicationWindow
from scyseqtools.applicationmenu import ApplicationMenu
import scyseqtools.encoder.utils as U
from scyseqtools.encoder.infoframe import InfoFrame
from scyseqtools.encoder.playercontrol import PlayerControl
from scyseqtools.encoder.playerbackends import prepare_video_display
from scyseqtools.encoder.sessionpanel import SessionPanel
from scyseqtools.encoder.applicationmenu import EncoderHome
from scyseqtools.encoder.codingframe import FrameworkFrame
from scyseqtools.encoder.codehistory import CodeHistoryPanel
from scyseqtools.encoder.codebookwidgets import WHEEL_EVENTS, reveal_editor_focus, scroll_editor
from scyseqtools.encoder.config import (
    get_cwd_file_path,
    get_encoder_layout,
    remember_encoder_layout,
    load_encoder_config,
)
from scyseqtools.encoder.newcode import NewCode
from scyseqtools.encoder.project import DESCRIPTOR, Project, Selection, check_writable, write_text
from scyseqtools.encoder.projectdialog import ProjectDetails

__version__ = '0.9'
__author__ = 'L. Pezard'
__licence__ = 'GPL'


class Application(ApplicationWindow):
    """
    Main ScySeqTools application class
    """
    def __init__(self):
        prepare_video_display()
        super().__init__()
        self.resizable(tkinter.TRUE, tkinter.TRUE)
        # Menu
        self.menu = ApplicationMenu(master=self)
        self['menu'] = self.menu
        self.bind("<FocusIn>", reveal_editor_focus, add="+")
        for event in WHEEL_EVENTS:
            self.bind(event, scroll_editor, add="+")
        self._reset_workflow()
        config = load_encoder_config(required_sections=("application",))
        self._cwd_file = get_cwd_file_path(config)
        self._default_folder = Path(config["application"]["default_cwd"]).expanduser()
        self._last_project = None
        self.project = None
        self._recent_selections = {}
        startup_error = None
        try:
            if self._cwd_file.is_file():
                saved = self._cwd_file.read_text(encoding="utf-8").rstrip("\r\n")
                if saved and Path(saved).expanduser().is_dir():
                    self._last_project = Path(saved).expanduser().resolve()
                    descriptor = self._last_project / DESCRIPTOR
                    if descriptor.exists() or descriptor.is_symlink():
                        self.project = Project.load(self._last_project)
        except (OSError, ValueError, RuntimeError) as error:
            startup_error = str(error)
        self.protocol("WM_DELETE_WINDOW", self.quit_session)
        self.home = EncoderHome(self)
        self._back_button = self._add_back_button(self, columnspan=2)
        self._back_button.grid_remove()
        self.home.show()
        if startup_error:
            tkinter.messagebox.showerror("Cannot restore project", startup_error, parent=self)

    def _reset_workflow(self):
        """Start with fresh editor, playback, and observation state."""
        self.state = {'media_loaded': False,
                      'code_loaded': False,
                      'data_loaded': False}

        self.__time_step = None
        # Old sessions omit the initial playback position from their time array.
        self.first_time_step = 0

        self.container = {'history': [], # [(date, observer, comment), ...]
                          'media': '', # path for the media file
                          'code': {}, # dictionary taken from the code file
                          'times': [], # sample times (in ms) taken from the player
                          'comments': [], # sample comments taken from codingframe
                          'data': {},
                          'version': __version__} # data

        self._context = "standard"
        self.newcode = None
        self._editor_focus_job = None
        self.info = None
        self.control = None
        self.framework = None
        self._control_window = None
        self._coding_window = None
        self._history_window = None
        self.code_history = None
        self._video_window = None
        self.video_surface = None
        self.recorded_steps = set()
        self.coding_workspace = None

# Working directory

    def browse_folder(self, subfolder=None, selection=Selection()):
        """Suggest an existing directory without creating project folders."""
        if self.project and self.project.root.is_dir():
            return self.project.browse(subfolder, selection) if subfolder else self.project.root
        root = self._last_project
        if root is None or not root.is_dir():
            root = self._default_folder if self._default_folder.is_dir() else Path.home()
        legacy = "data" if subfolder == "codebooks" else subfolder
        if legacy and (root / legacy).is_dir():
            return root / legacy
        return root

    def prepare_output_folder(self, kind, selection, parent):
        if self.project is None:
            return self.browse_folder(None if kind == "codebooks" else kind)
        folder = self.project.directory(kind, selection)
        try:
            if not self.project.root.is_dir():
                raise ValueError("The open project folder is unavailable.")
            check_writable(folder / "output", self.project.root)
            if folder.resolve() != folder:
                raise ValueError("The suggested output folder points to a different location.")
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError, RuntimeError) as error:
            tkinter.messagebox.showerror("Cannot prepare save folder",
                                         f"{error}\n\nChoose another location.", parent=parent)
            return self.browse_folder(kind, selection)
        return folder

    def choose_save_folder(self, parent, selection=None):
        if selection is None:
            return self.browse_folder("data")
        return self.prepare_output_folder("data", selection, parent)

    def recent_selection(self):
        if self.project:
            return self._recent_selections.get(self.project.id, Selection())
        return Selection()

    def remember_selection(self, selection):
        if self.project and selection:
            self._recent_selections[self.project.id] = selection

    def open_project(self, *, new=False):
        name = filedialog.askdirectory(parent=self, initialdir=self.browse_folder(),
                                       title="Choose project folder", mustexist=True)
        if not name:
            return
        try:
            root = Path(name).resolve()
            descriptor = root / DESCRIPTOR
            if descriptor.exists() or descriptor.is_symlink():
                project = Project.load(root)
                if new:
                    tkinter.messagebox.showinfo("Existing project", "This folder already has a project.",
                                                parent=self)
            else:
                project = ProjectDetails(self, Project.new(root)).result
            if project is None:
                return
            write_text(self._cwd_file, str(root))
        except (OSError, ValueError, RuntimeError) as error:
            tkinter.messagebox.showerror("Cannot open project", str(error), parent=self)
            return
        self.project = project
        self._last_project = root
        self.home.update_project()

    def edit_project(self, parent=None, *, media_folders=()):
        if self.project is None:
            return False
        project = ProjectDetails(parent or self, self.project, media_folders=media_folders).result
        if project is None:
            return False
        self.project = project
        self.home.update_project()
        return True

    def close_project(self):
        try:
            self._cwd_file.unlink(missing_ok=True)
        except OSError as error:
            tkinter.messagebox.showerror("Cannot close project", str(error), parent=self)
            return
        self.project = None
        self._last_project = None
        self.home.update_project()

# Home screen and menu commands
#-----------------------

    def _add_back_button(self, window, columnspan=1):
        button = ttk.Button(window, text="Back to main menu",
                            command=lambda: self._request_home(window))
        button.grid(row=0, column=0, columnspan=columnspan, sticky="w",
                    padx="6p", pady="4p")
        return button

    def _enter_workflow(self):
        self.cwd = self.project.root if self.project else self._last_project
        self.home.hide()
        self._back_button.grid()

    def _request_home(self, window):
        question = "Return to the main menu?"
        message = None
        if self.newcode is not None and self.newcode.has_input():
            message = (
                f"{question} Any unsaved edits will be discarded. "
                "Files you already saved will be kept."
            )
        elif self.framework is not None and self.framework.has_edits():
            if self.time_step in self.recorded_steps:
                message = (
                    "Your unsaved changes to this observation's codes or comment "
                    f"will be discarded. {question}"
                )
            else:
                message = (
                    "The current unrecorded observation will be discarded, "
                    f"including any code selections and comment. {question}"
                )
        elif self.recorded_steps:
            message = f"Recorded observations are saved. {question}"
        elif any(self.state.values()):
            message = f"No observations have been recorded yet. {question}"

        if message is not None and not tkinter.messagebox.askokcancel(
            "Back to main menu", message, parent=window, default="cancel",
        ):
            return
        self._return_home()

    def _return_home(self):
        self._close_workflow()
        self._reset_workflow()
        self._back_button.grid_remove()
        for column in (0, 1, 2):
            self.grid_columnconfigure(column, weight=0)
        for row in (1, 2, 3):
            self.grid_rowconfigure(row, weight=0)
        self.title("scyseqtools")
        self.deiconify()
        self.lift()
        self.home.show()

    def new_code(self):
        """Application for defining a new coding framework.
        """
        self._enter_workflow()
        self.newcode = NewCode(parent=self)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.newcode.grid(row=1, column=0, sticky=U.sticky_all)
        self._editor_focus_job = self.after_idle(self.newcode.focus_first_field)

    def finish_new_code(self):
        """Return to the home screen after saving a code."""
        self._return_home()

    def start_session(self):
        self._open_session((tkinter.NORMAL, tkinter.DISABLED, tkinter.DISABLED))

    def retrieve_session(self):
        self._open_session((tkinter.DISABLED, tkinter.DISABLED, tkinter.NORMAL))

    def _open_session(self, states):
        self._enter_workflow()
        self.encoder_layout = get_encoder_layout(self.cwd)
        self.info = InfoFrame(self, states=states)
        self.geometry("")
        self._place_session(self.detached_layout)

    @property
    def detached_layout(self):
        """Whether encoder content should be split into separate windows."""
        return self.encoder_layout == "detached"

    def switch_session_layout(self):
        detached = self.info.detach_windows.get()
        if detached == self.detached_layout:
            return
        try:
            self._place_session(detached)
            # A user-sized Information window may be too small for the full grid.
            self.geometry("")
        except tkinter.TclError as error:
            self.info.detach_windows.set(self.detached_layout)
            self._place_session(self.detached_layout)
            tkinter.messagebox.showerror("Cannot switch layout", str(error), parent=self)
            return
        self.encoder_layout = "detached" if detached else "embedded"
        try:
            remember_encoder_layout(self.encoder_layout)
        except OSError as error:
            tkinter.messagebox.showwarning("Cannot remember layout", str(error), parent=self)

    def _place_session(self, detached):
        has_video = self._video_window is not None
        side_column = 1 if has_video and not detached else 0
        title = "Information" if detached else "Encoder"
        self.title(f"ScySeqTools - {title} - version: {__version__}")
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0)
        self.columnconfigure(2, weight=int(not detached and self._history_window is not None))
        self.rowconfigure(1, weight=1)
        self.rowconfigure(3, weight=int(not detached and self._coding_window is not None))
        self.info.grid(row=1, column=side_column, sticky="nsew")
        if self._history_window is not None:
            self._history_window.place_panel(detached)
        if has_video:
            self._video_window.place_panel(detached)
        if self._control_window is not None:
            self._control_window.grid_position["column"] = side_column
            self._control_window.place_panel(detached)
        if self._coding_window is not None:
            self._coding_window.place_panel(detached)

    def _session_panel(self, title, **position):
        return SessionPanel(self, f"ScySeqTools - {title} - version: {__version__}", **position)

    def focus_information(self):
        self.deiconify()
        self.lift()
        self.info.detach_check.focus_force()

    def _close_workflow(self):
        if self._editor_focus_job is not None:
            self.after_cancel(self._editor_focus_job)
        self.close_media_player(update_layout=False)

        for widget in (self._coding_window, self._history_window, self.info, self.newcode):
            if widget is not None and widget.winfo_exists():
                widget.destroy()

    def quit_session(self):
        """Close the current workflow and exit the encoder."""
        self._close_workflow()
        self.destroy()

# Functions related to infoframe
#-------------------------------

    def make_media_player(self, fname, has_video=None, *, backend_name=None):
        """Map the drawing surface before the backend starts playback."""
        if has_video is None:
            has_video = "Video" in U.media_track_types(fname)
        try:
            self._control_window = self._session_panel(
                "Control", scale_style="EncoderControl", row=2, column=0,
            )
            window_id = None
            if has_video:
                self._video_window = self._session_panel("Video", row=1, column=0, rowspan=2)
                self.video_surface = tkinter.Frame(self._video_window, background="black",
                                                   width=480, height=270)
                self.video_surface.grid(row=1, column=0, sticky="nsew")
            if not self.detached_layout:
                self.geometry("")
            self._place_session(self.detached_layout)
            if has_video:
                self.update_idletasks()
                window_id = self.video_surface.winfo_id()
            self.control = PlayerControl(
                self._control_window.content_parent, fname, application=self, window_id=window_id,
                backend_name=backend_name,
            )
            self._control_window.set_content(self.control)
        except Exception as error:
            self.close_media_player()
            tkinter.messagebox.showerror("Cannot open media player", f"{fname}\n\n{error}", parent=self)
            return False
        self.state['media_loaded'] = True
        self.container['media'] = Path(fname).absolute().as_posix()
        return True

    def close_media_player(self, *, update_layout=True):
        if self.control is not None and self.control.winfo_exists():
            self.control.shutdown()
        for window in (self._control_window, self._video_window):
            if window is not None and window.winfo_exists():
                window.destroy()
        self.control = self._control_window = None
        self.video_surface = self._video_window = None
        self.state['media_loaded'] = False
        self.container['media'] = ''
        if update_layout:
            self._place_session(self.detached_layout)

    def make_coding_frame(self, fname, definition=None):
        """Build both coding panels before adding them to the session layout."""
        try:
            self.__make_coding_workspace()
            self.framework = FrameworkFrame(
                parent=self.coding_workspace,
                filename=fname,
                application=self,
                definition=definition,
            )
            save_status_label = tkinter.Label(
                self.coding_workspace,
                textvariable=self.framework.save_status,
                background=self.coding_workspace.cget("background"),
                anchor="nw", justify="left", height=2,
            )
            save_status_label.grid(row=0, column=0, columnspan=2, sticky="w")
            self.framework.grid(row=1, column=0, sticky=U.sticky_all, padx=6, pady=(4, 0))
            self._coding_window.set_content(self.coding_workspace)
            self._history_window = self._session_panel("Code History", row=1, column=2, rowspan=3)
            self.code_history = CodeHistoryPanel(self._history_window, self.goto_recorded_step)
            self.code_history.set_framework(self.framework.encoding)
            self.code_history.grid(row=1, column=0, sticky="nsew")
            if not self.detached_layout:
                self.geometry("")
            self._place_session(self.detached_layout)
        except Exception as error:
            self.close_coding_frame()
            tkinter.messagebox.showerror("Cannot load code file", str(error), parent=self)
            return False
        self.state['code_loaded'] = True
        return True

    def close_coding_frame(self):
        for window in (self._coding_window, self._history_window):
            if window is not None:
                window.destroy()
        self.framework = self.coding_workspace = self._coding_window = None
        self.code_history = self._history_window = None
        self.state['code_loaded'] = False
        self.container['code'] = {}
        self._place_session(self.detached_layout)

    def restore_recording(self, record, recorded_steps):
        times = record["times"]
        sample_times_only = recorded_steps and len(times) == len(recorded_steps)
        first_step = 1 if sample_times_only else 0
        self.code_history.load(record["data"], {s: times[s - first_step] for s in sorted(recorded_steps)})
        self.container.update(record)
        self.recorded_steps = recorded_steps
        self.control.times = times
        self.first_time_step = first_step
        self.framework.data = self.container["data"]
        self.framework.coding_comments = record["comments"]

    def step_time(self, step):
        """Translate a coding step to the timestamp in this session's original format."""
        return self.control.times[step - self.first_time_step]

    def confirm_leave_step(self):
        if not self.framework or not self.framework.has_edits():
            return True
        return tkinter.messagebox.askokcancel(
            "Unrecorded changes", "Discard the code or comment changes to this step?",
            parent=self.framework.winfo_toplevel(), default="cancel",
        )

    def goto_recorded_step(self, step):
        if step not in self.recorded_steps or not self.confirm_leave_step():
            return False
        self.control.pause_for_seek()
        if self.time_step is not None and self.time_step > max(self.recorded_steps):
            # Drop only the pending playback boundary when its draft is abandoned.
            del self.control.times[self.time_step - self.first_time_step:]
        self._show_step(step)
        self.framework.config_processing_buttons("normal" if self.context == "processing" else "disabled")
        return True

    def _show_step(self, step):
        self.__time_step = step
        self.control.time = self.step_time(step)
        self.framework.display_codes(step)
        self.code_history.select(step, reveal=True)
        self.context = self.context

    def __make_coding_workspace(self):
        """
        Create the lower panel that holds the coding widgets.
        """
        config = load_encoder_config(
            self.cwd, required_sections=("codingframework",)
        )
        coding_config = config["codingframework"]
        self._coding_window = self._session_panel(
            "Coding framework", scale_style="EncoderCoding", row=3, column=0, columnspan=2,
        )
        self.coding_workspace = tkinter.LabelFrame(self._coding_window.content_parent)
        self.coding_workspace.configure(
            background=coding_config["background"],
            borderwidth=coding_config.getint("borderwidth"),
            padx=12,
            pady=8,
            relief=coding_config["relief"],
            text='Coding framework: ',
            font="TkHeadingFont",
        )
        self.coding_workspace.grid_columnconfigure(0, weight=1)
        self.coding_workspace.grid_columnconfigure(1, weight=1)
        self.coding_workspace.grid_rowconfigure(1, weight=1)

    @property
    def context(self):
        return self._context

    @context.setter
    def context(self, value):
        if value == "initial":
            self._context = "processing"
            print('Context Initial')
            self.control.config_buttons({self.control.play_but : 'normal',
                                    self.control.back_but : 'disabled',
                                    self.control.forward_but : 'disabled',
                                    self.control.mode_check : 'disabled',
                                    self.control.period_ent : 'disabled',
                                    self.control.time_ent: 'disabled'})
            assert len(self.control.times) == 0
            self.control.times.append(self.control.time)

            self.container['times'] = self.control.times
            self.container['data'] = self.framework.data

            self.__time_step = 0
            print('TIME_STEP: ', self.time_step)

        elif value == "resume":
            self._context = "processing"
            print('Context Resume session')
            self.control.config_buttons({self.control.mode_check : 'disabled',
                                    self.control.period_ent : 'disabled',
                                    self.control.time_ent: 'disabled'})

            if not self.control.times:
                self.control.times.append(self.control.time)
            step = self.time_step
            if step not in self.recorded_steps:
                step = max(self.recorded_steps, default=0)
            self._show_step(step)
            self.framework.config_processing_buttons("normal" if step in self.recorded_steps else "disabled")
            print('TIME_STEP: ', self.time_step)

        elif value == "processing":
            if self.control.state != "paused":
                self.control.config_buttons({self.control.play_but: "disabled",
                                             self.control.back_but: "disabled",
                                             self.control.forward_but: "disabled"})
                return
            print('Context Processing')
            print("Recorded steps : ", self.recorded_steps)
            self.control.play_but.config(state='normal')
            if self.time_step == self.first_time_step:
                self.control.back_but.config(state='disabled')
            else:
                self.control.back_but.config(state='normal')

            if len(self.recorded_steps) > self.time_step :
                self.control.forward_but.config(state='normal')
            else :
                self.control.forward_but.config(state='disabled')

        elif value == 'not_recorded':
            self.control.config_buttons({self.control.play_but : 'disabled',
                                         self.control.back_but : 'disabled',
                                         self.control.forward_but : 'disabled',
                                         self.control.mode_check : 'disabled',
                                         self.control.period_ent : 'disabled',
                                         self.control.time_ent: 'disabled'})
            self.framework.config_processing_buttons('normal')
            # self.info.save_data()

        elif value == 'standard':
            if self.state['code_loaded'] :
                if self.control.state == 'paused' :
                    self.framework.spec_frame.start_but.config(state='normal')

                elif self.control.state in ['s_playing', 'c_playing']:
                    self.framework.spec_frame.start_but.config(state='disabled')

        else: # FIXME: raise error?
            pass

    @property
    def times_length(self):
        return len(self.control.times)

    @property
    def time_step(self):
        return self.__time_step

    @time_step.setter
    def time_step(self, value):

        last = self.times_length - 1 + self.first_time_step
        if value == '1p':
            if self.time_step == last and self.control.time > self.step_time(last):
                self.control.times.append(self.control.time)
                last += 1
            step = min(self.time_step + 1, last)
        elif value in (1, -1):
            step = max(self.first_time_step, min(self.time_step + value, last))
        elif value == 'last':
            step = last
        elif value == 'last_recorded':
            step = max(self.recorded_steps, default=last)
        else:
            return
        self._show_step(step)
        self.framework.config_processing_buttons("normal" if value == '1p' else "disabled")

# FIXME: Not sure this is still needed
#    def disable_load_data(self):
#        self.menu.fileMenu.entryconfig(4, state=tkinter.DISABLED)
#        self.info.data_load.config(state=tkinter.DISABLED)
#
#    def disable_load_media(self):
#        self.menu.fileMenu.entryconfig(3, state=tkinter.DISABLED)
#        self.info.media_load.config(state=tkinter.DISABLED)
#
#    def disable_load_code(self):
#        self.menu.fileMenu.entryconfig(2, state=tkinter.DISABLED)
#        self.info.code_load.config(state=tkinter.DISABLED)
#
#    def enable_load_data(self):
#        self.menu.fileMenu.entryconfig(4, state=tkinter.NORMAL)
#        self.info.data_load.config(state=tkinter.NORMAL)
#
#    def freeze(self):
#        """ cannot change step
#        """
#        self.control.mode_check.configure(state=tkinter.DISABLED)
#        self.control.period_ent.configure(state=tkinter.DISABLED)
#        self.control.time_ent.configure(state=tkinter.DISABLED)

#    def get_mode_and_period(self, encoding):
#        period = encoding['period']
#
#        if period is None:
#            # self.player_mode.set("continuous")
## FIXME: est que player ne serait pa mieux que control?
#            self.control.mode = "continuous"
#            tkinter.messagebox.showinfo('Continuous not implemented',
#                                   'Irregular sampling not implemented')
#            raise NotImplementedError()
#        else:
#            #self.player_mode.set("regular")
#            self.control.mode = "regular"
#            # self.period_display.set(str(period))

def _run_application():
    """Launch the encoder home screen."""
    Application().mainloop()


if __name__ == "__main__":
    _run_application()
