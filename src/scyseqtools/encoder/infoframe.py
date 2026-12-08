from copy import deepcopy
import json

from pathlib import Path

import tkinter
import tkinter.filedialog
import tkinter.messagebox
from tkinter.colorchooser import askcolor

import ttkbootstrap as ttk

from scyseqtools.encoder.config import get_encoder_player, load_encoder_config, remember_encoder_player
from scyseqtools.encoder.mediadialog import MediaImportDialog, MediaPlacementDialog
from scyseqtools.encoder.playerbackends import SUPPORTED_BACKENDS
from scyseqtools.encoder.project import (
    CDX_FILETYPES, JOD_FILETYPES, Selection, check_writable, rater_name_key, read_cdx, write_text,
)
from scyseqtools.encoder.projectdialog import LegacyRaterDialog, ProjectSelectors
from scyseqtools.encoder.raters import ConfirmLegacyRater, prepare_rater_folder, reserve_rater
import scyseqtools.encoder.utils as U

#### leomodif : on met ces variables dans config.ini directement

#bd = 2 # borderwidth
#info_bg = 'yellow' # information background
#disabled_bg = 'light grey' # disabled background
#relief = 'groove'
#filename_width = 30
# relief in ['flat', 'raised', 'sunken', 'solid', 'ridge', 'groove']


def coded_sample_lengths(data):
    """
    Return the lengths of all coded sequences in a ScySeqTools data container.
    """
    lengths = []
    for site_data in data.values():
        if not isinstance(site_data, dict):
            continue
        for sequence in site_data.values():
            if hasattr(sequence, "__len__"):
                lengths.append(len(sequence))
    return lengths


def resume_step_count(data, comments=None):
    """
    Infer how many regular-coding steps can safely be resumed.
    """
    lengths = coded_sample_lengths(data)
    if lengths:
        return min(lengths)
    if comments:
        return len(comments)
    return 0


def normalize_resume_data(record):
    """
    Normalize loaded session state without relying on the number of times.
    """
    data = record.get("data", {})
    comments = list(record.get("comments", []))
    times = list(record.get("times", []))
    count = resume_step_count(data, comments)

    if len(comments) < count:
        comments.extend([""] * (count - len(comments)))
    elif len(comments) > count:
        comments = comments[:count]

    if len(times) < count:
        period = record.get("code", {}).get("period")
        step = round(float(period) * 1000) if period else 0
        if times:
            last = times[-1]
            times.extend(last + step * i for i in range(1, count - len(times) + 1))
        else:
            times = [step * index for index in range(count + 1)]

    return {
        "times": times,
        "comments": comments,
        "recorded_steps": set(range(1, count + 1)),
    }

class InfoFrame(tkinter.LabelFrame):

    def __init__(self, parent, states=[None, None, None]):
        tkinter.LabelFrame.__init__(self, parent)
        self.application = parent

        config = load_encoder_config(
            self.application.cwd, required_sections=("infoframe", "playercontrol")
        )

        bd = config['infoframe'].getint('borderwidth')
        info_bg = config['infoframe']['background']
        relief = config['infoframe']['relief']
        disabled_bg = config['infoframe']['disabled_bg']
        filename_width = config['infoframe'].getint('filename_width')
        self.configure(background=info_bg, borderwidth=bd, padx=12, pady=10,
                       relief=relief, text='Information: ', font='TkHeadingFont')

        self.grid_columnconfigure(1, weight=1)

        self.code_file = tkinter.StringVar()
        self.media_file = tkinter.StringVar()
        self.data_file = tkinter.StringVar()
        self.session_path = None
        self._saved_record = None
        self._coding_selection = None
        self._pending_rater = ""
        self._code_source = None
        self._accepted_code_session = None
        self._standalone_media = False
        self._rater_default = ""
        self.selectors = None
        if parent.project:
            selection = Selection() if states[0] == tkinter.NORMAL else parent.recent_selection()
            self.selectors = ProjectSelectors(self, parent.project, selection,
                                              on_change=self.prefill_rater)
            self.selectors.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 6))
            self.project_details = ttk.Button(self, text="Project Details…", command=self._edit_project)
            self.project_details.grid(row=6, column=1, columnspan=3, sticky="e")

        self.player_label = tkinter.Label(self, text="Player", background=info_bg)
        self.player_label.grid(row=1, column=0, sticky="w")
        self.player_select = ttk.Combobox(
            self, values=[name.upper() for name in SUPPORTED_BACKENDS], state="readonly", width=8,
        )
        self.player_select.set(get_encoder_player(config["playercontrol"]).upper())
        self.player_select.grid(row=1, column=1, sticky="w", pady=(0, 4))
        self.player_select.bind("<<ComboboxSelected>>", self._select_player)
        self._player_selected = False

        # Directory
        self.directory_label = tkinter.Label(self, text='Media directory: ', background = info_bg)
        self.directory_label.grid(row=2, column=0, sticky=tkinter.W)
        self.directory_msg = tkinter.Label(self, text= 'Please load file', background=info_bg)
        self.directory_msg.configure(anchor=tkinter.W)
        self.directory_msg.grid(row=2, column=1, sticky=U.sticky_all)

        # Media File
        self.media_label = tkinter.Label(self, text='Media file: ', background=info_bg)
        self.media_label.grid(row=3, column=0, sticky=tkinter.W)
        media_msg = tkinter.Entry(self, textvariable=self.media_file,
                                        state=tkinter.DISABLED,
                                        width=filename_width,
                                        disabledbackground=disabled_bg)
        media_msg.grid(row=3, column=1, sticky=U.sticky_all, pady=2)
        self.media_load = ttk.Button(self, text='Load', state=states[0], command=self.ask_media,
                                     bootstyle='primary outline')
        self.media_load.grid(row=3, column=2, padx=(6, 0), pady=2, sticky='ew')

        # Code File
        self.code_label = tkinter.Label(self, text='Code file: ',
                                         background=info_bg)
        self.code_label.grid(row=4, column=0, sticky=tkinter.W)

        code_msg = tkinter.Entry(self, textvariable=self.code_file,
                                       state=tkinter.DISABLED,
                                       width=filename_width,
                                       disabledbackground=disabled_bg)
        code_msg.grid(row=4, column=1, sticky=U.sticky_all, pady=2)
        self.code_load = ttk.Button(self, text='Load', state=states[1], command=self.ask_code,
                                    bootstyle='primary outline')
        self.code_load.grid(row=4, column=2, padx=(6, 0), pady=2, sticky='ew')

        # Data File
        self.data_label = tkinter.Label(self, text='Data file: ',
                                         background=info_bg)
        self.data_label.grid(row=5, column=0, sticky=tkinter.W)
        data_msg = tkinter.Entry(self, textvariable=self.data_file,
                                       state=tkinter.DISABLED,
                                       width=filename_width,
                                       disabledbackground=disabled_bg)
        data_msg.grid(row=5, column=1, sticky=U.sticky_all, pady=2)
        self.data_load = ttk.Button(self, text='Load', state=states[2], command=self.ask_data,
                                    bootstyle='primary outline')
        self.data_load.grid(row=5, column=2, padx=(6, 0), pady=2, sticky='ew')
        self.save_as_button = ttk.Button(self, text="Save As…", state="disabled", command=self.save_as)
        self.save_as_button.grid(row=5, column=3, padx=(4, 0), sticky="w")

        self.detach_windows = tkinter.BooleanVar(self, value=parent.detached_layout)
        self.detach_check = tkinter.Checkbutton(
            self, text="Detach windows", variable=self.detach_windows,
            command=parent.switch_session_layout, background=info_bg,
        )
        self.detach_check.grid(row=6, column=0, columnspan=3, pady=(6, 0), sticky="w")

# Interface elements
        self.elements = [self, self.player_label, self.directory_label, self.media_label,
                         self.data_label, self.code_label, self.directory_msg]

        self.bind('<Button-3>', self.change_color)

    @property
    def project(self):
        return self.application.project

    def _selection(self):
        return self.selectors.get() if self.selectors else Selection()

    def _edit_project(self, media_folders=()):
        selection = self._selection()
        if self.application.edit_project(self, media_folders=media_folders):
            self.selectors.project = self.project
            self.selectors.set(selection)
            self.prefill_rater()

    def prefill_rater(self):
        framework = self.application.framework
        if framework is None or self.project is None:
            return
        specification = framework.spec_frame
        name = self.project.rater_names.get(self._selection().rater, "")
        if name or specification.person.get() == self._rater_default:
            specification.person.set(name)
        specification.person_ent.configure(state="readonly" if name else "normal")
        self._rater_default = name

    def confirm_rater_name(self, name):
        if not self.project or self.session_path is not None or self._standalone_media:
            return True
        selection = self._selection()
        if not selection.rater or not self.project.has_session(selection):
            return True
        key = rater_name_key(name)
        for rater_id, registered in self.project.rater_names.items():
            if rater_id != selection.rater and rater_name_key(registered) == key:
                tkinter.messagebox.showerror(
                    "Rater name already registered",
                    f"Select {registered} ({rater_id}) in Information to reuse that rater.",
                    parent=self,
                )
                return False
        return True

    def _confirm_code_session(self, filename, selection):
        if not self.project or not selection.session:
            return True
        folders = self.project.path_folders(Path(filename), "codebooks")
        target = self.project.directory("codebooks", selection)
        if (not folders or Path(filename).absolute().parent == target
                or self._accepted_code_session == selection.session_only()):
            return True
        if tkinter.messagebox.askyesno(
            "Use shared codebook",
            f"This codebook is in {' / '.join(folders)}. Use it for {target.parent.name} / {target.name}?",
            parent=self, default="no",
        ):
            self._accepted_code_session = selection.session_only()
            return True
        return False

    def confirm_coding_context(self):
        if not self.project or self.session_path is not None or self._standalone_media:
            return True
        return not self._code_source or self._confirm_code_session(self._code_source, self._selection())

    def coding_started(self, rater):
        if self.selectors:
            if (self.session_path is None and not self._standalone_media
                    and self.project.has_session(self._selection())):
                self._coding_selection = self._selection()
                self._pending_rater = rater
            self.selectors.freeze()
            self.project_details.configure(state="disabled")

    def _media_tracks(self, filename):
        try:
            tracks = U.media_track_types(filename)
        except (OSError, ValueError, RuntimeError) as error:
            tkinter.messagebox.showerror("Cannot load media file", str(error), parent=self)
            return None
        if not tracks.intersection({"Video", "Audio"}):
            tkinter.messagebox.showinfo("Cannot load media file", filename, parent=self)
            return None
        return tracks

    def _load_media(self, filename, *, tracks=None):
        if tracks is None:
            tracks = self._media_tracks(filename)
        if tracks is None:
            return False
        return self.application.make_media_player(
            filename, has_video="Video" in tracks, backend_name=self.player_select.get().lower(),
        )

    def _select_player(self, _event):
        self._player_selected = True

    def _finish_media_load(self, filename):
        path = Path(filename)
        self.directory_msg.config(text=str(path.parent))
        self.media_file.set(path.name)
        self.player_select.configure(state="disabled")
        if self._player_selected:
            try:
                remember_encoder_player(self.player_select.get().lower())
            except OSError as error:
                tkinter.messagebox.showwarning("Cannot remember player", str(error), parent=self)

    def ask_media(self):
        selection = self._selection()
        filename = tkinter.filedialog.askopenfilename(
            parent=self, initialdir=self.application.browse_folder("media", selection)
        )
        if not filename:
            return
        tracks = self._media_tracks(filename)
        if tracks is None:
            return
        media_selection = None
        if self.project:
            chosen = self._choose_project_media(filename, selection)
            if chosen is None:
                return
            filename, media_selection = chosen
        if not self._load_media(filename, tracks=tracks):
            return
        if self.selectors:
            self._standalone_media = media_selection is None
            if self._standalone_media:
                self.selectors.set(Selection())
                self.selectors.grid_remove()
                ttk.Label(self, text="Standalone recording").grid(
                    row=0, column=0, columnspan=4, sticky="w", pady=(0, 6),
                )
            else:
                self.selectors.set(media_selection)
            self.selectors.freeze(session_only=not self._standalone_media)
            self.project_details.configure(state="disabled")
        self.media_load.config(state="disabled")
        self.code_load.config(state="normal")
        self._finish_media_load(filename)

    def _choose_project_media(self, filename, selection):
        folders = self.project.path_folders(Path(filename), "media")
        mapped = self.project.mapped_selection(folders)
        if folders and not mapped.session and tkinter.messagebox.askyesno(
            "Register media folders",
            f"Register {' / '.join(folders)} as a participant and session in this project?",
            parent=self,
        ):
            self._edit_project(folders)
            mapped = self.project.mapped_selection(folders)
            selection = self._selection()
        mapped_folder = None
        if mapped.session:
            mapped = Selection(mapped.participant, mapped.session, selection.rater)
            if (selection.participant in ("", mapped.participant)
                    and selection.session in ("", mapped.session)):
                return filename, mapped
            mapped_folder = self.project.directory("media", mapped)

        target = self.project.directory("media", selection) if self.project.has_session(selection) else None
        choice = MediaPlacementDialog(self, filename, target, mapped_folder).result
        if choice == "standalone":
            return filename, None
        if choice == "mapped":
            return filename, mapped
        if choice == "select":
            label = "Session" if selection.participant else "Participant"
            available = (self.project.sessions(selection.participant) if selection.participant
                         else self.project.participants)
            if available:
                self.selectors.boxes[label].focus_set()
            else:
                self.project_details.focus_set()
        if choice != "copy":
            return None

        copy = MediaImportDialog(self, self.project, selection, filename)
        if copy.error is not None:
            tkinter.messagebox.showerror("Cannot copy recording", f"{target}\n\n{copy.error}", parent=self)
        if copy.result is None:
            return None
        return copy.result.as_posix(), selection

    def ask_code(self):
        if self.application.control.state in ["c_playing", "s_playing"]:
            self.application.control.dopause()

        selection = self._selection()
        filename = tkinter.filedialog.askopenfilename(
            parent=self, initialdir=self.application.browse_folder("codebooks", selection),
            filetypes=JOD_FILETYPES,
        )
        if not filename:
            return
        if Path(filename).suffix.lower() != ".jod":
            tkinter.messagebox.showinfo("Cannot load code file", filename, parent=self)
            return
        if not self._confirm_code_session(filename, selection):
            return
        if not self.application.make_coding_frame(filename):
            return
        self._code_source = filename
        self.prefill_rater()
        self.code_file.set(filename)
        self.code_load.config(state="disabled")

    def ask_data(self):
        filename = tkinter.filedialog.askopenfilename(
            parent=self, initialdir=self.application.browse_folder("data", self._selection()),
            filetypes=[*CDX_FILETYPES, ("All files", "*.*")],
        )
        if filename:
            self.read_data(filename)

    def _resume_selection(self, path, data):
        if not self.project:
            return None
        if "project_context" in data:
            try:
                selection = self.project.stored_selection(data["project_context"])
                self.project.check_data_location(path.parent, selection)
                if path.resolve().parent != path.parent:
                    self.project.check_data_location(path.resolve().parent, selection)
                return selection
            except (ValueError, OSError, RuntimeError) as error:
                if not tkinter.messagebox.askyesno("Project identity conflict",
                                                   f"{error}\n\nOpen this file as standalone?",
                                                   parent=self, default="no"):
                    raise ValueError from None
                return None
        selection = self.project.mapped_selection(self.project.path_folders(path, "data"))
        if self.project.complete(selection) and tkinter.messagebox.askyesno(
            "Confirm sequence folders",
            f"Use {' / '.join(self.project.directory('data', selection).parts[-3:])} for this sequence?",
            parent=self, default="no",
        ):
            return selection
        return None

    def _locate_source(self, value, kind, selection, title, filetypes=None):
        if isinstance(value, str) and value and Path(value).is_file():
            return value
        options = {} if filetypes is None else {"filetypes": filetypes}
        return tkinter.filedialog.askopenfilename(
            title=title, parent=self, initialdir=self.application.browse_folder(kind, selection),
            **options,
        )

    def read_data(self, fname):
        path = Path(fname).absolute()
        try:
            data = read_cdx(path)
            definition = data["code"]
            media = data["media"]
            if not isinstance(definition, dict) or not isinstance(media, str):
                raise ValueError("The sequence has invalid codebook or media information.")
        except (OSError, ValueError, KeyError, TypeError) as error:
            tkinter.messagebox.showerror("Cannot open sequence", str(error), parent=self)
            return False
        try:
            selection = self._resume_selection(path, data)
        except ValueError:
            return False
        browse_selection = selection or self._selection()
        code = definition.get("filename", "")
        embedded = "sites" in definition and "codes" in definition
        if not embedded:
            code = self._locate_source(code, "codebooks", browse_selection, "Locate Codebook…",
                                       JOD_FILETYPES)
            if not code:
                return False
        media = self._locate_source(media, "media", browse_selection, "Locate Media…")
        if not media:
            return False
        if not self._load_media(media):
            return False
        if not self.application.make_coding_frame(code, definition=definition if embedded else None):
            self.application.close_media_player()
            return False

        data["code"] = self.application.container["code"]
        data["media"] = self.application.container["media"]
        saved = deepcopy(data)
        try:
            resume_state = normalize_resume_data(data)
            if len(resume_state["times"]) > len(data.get("times", [])):
                data["timestamps_estimated"] = True
            data["times"] = resume_state["times"]
            data["comments"] = resume_state["comments"]
            self.application.restore_recording(data, resume_state["recorded_steps"])
        except (ValueError, TypeError, LookupError, AttributeError, ArithmeticError, tkinter.TclError) as error:
            self.application.close_coding_frame()
            self.application.close_media_player()
            tkinter.messagebox.showerror("Cannot open sequence", str(error), parent=self)
            return False
        self._coding_selection = selection
        if self.selectors:
            self.selectors.set(selection or Selection())
            self.selectors.freeze()
            self.project_details.configure(state="disabled")
            self.prefill_rater()
        self.application.remember_selection(selection)
        self._commit_path(path, saved)
        self.code_file.set(code or "Embedded in session")
        self.application.state["data_loaded"] = True
        self.data_load.config(state="disabled")
        self._finish_media_load(media)
        return True

    def save_data(self, record, parent):
        """Write the proposed record before committing the sample in the UI."""
        path = self.session_path
        if path is None:
            return self._save_new(record, parent)
        try:
            check_writable(path, self.project.root if self.project else None)
            if not path.is_file():
                raise ValueError(f"{path}\n\nThe open file moved or was removed. Reopen it or use Save As.")
            write_text(path.resolve(), json.dumps(record))
        except (OSError, ValueError, RuntimeError) as error:
            tkinter.messagebox.showerror("Cannot save session", str(error), parent=parent)
            return False
        self._commit_path(path, record)
        return True

    def save_as(self):
        if self._saved_record is not None:
            return self._save_new(self._saved_record, self)
        return False

    def _prepare_first_rater_save(self, parent):
        confirmed = None
        while True:
            try:
                project, selection = reserve_rater(
                    self.project, self._coding_selection, self._pending_rater, confirmed)
                folder = prepare_rater_folder(project, selection)
            except ConfirmLegacyRater as error:
                confirmed = LegacyRaterDialog(parent, self._pending_rater, error.candidates).result
                if confirmed is None:
                    return None
            except (OSError, ValueError, RuntimeError) as error:
                tkinter.messagebox.showerror("Cannot prepare rater folder", str(error), parent=parent)
                return None
            else:
                self.application.project = project
                self._coding_selection = selection
                self.selectors.project = project
                self.selectors.set(selection)
                self.application.remember_selection(selection)
                return folder

    def _save_new(self, record, parent):
        if self._pending_rater:
            folder = self._prepare_first_rater_save(parent)
        else:
            folder = (self.application.choose_save_folder(parent, self._coding_selection)
                      if self._coding_selection else self.application.choose_save_folder(parent))
        if folder is None:
            return False
        selection = self._coding_selection
        initial_name = self.session_path.stem + "-copy.cdx" if self.session_path else ""
        identity = record.get("project_context", {})
        after = identity.get("sequence_number", 0) if selection and isinstance(identity, dict) else 0
        while True:
            try:
                if selection:
                    initial_name, _ = self.project.next_sequence(selection, folder, after=after)
            except (OSError, RuntimeError) as error:
                tkinter.messagebox.showerror("Cannot inspect save folder", str(error), parent=parent)
                return False
            filename = tkinter.filedialog.asksaveasfilename(
                parent=parent, initialdir=folder, initialfile=initial_name,
                defaultextension=".cdx", filetypes=CDX_FILETYPES,
            )
            if not filename:
                return False
            path = Path(filename if filename.lower().endswith(".cdx") else filename + ".cdx").absolute()
            try:
                check_writable(path, self.project.root if self.project else None)
                if selection:
                    self.project.check_data_location(path.parent, selection)
                    name, identity = self.project.next_sequence(selection, path.parent, after=after)
                    if path.name != name and not tkinter.messagebox.askyesno(
                        "Use project sequence name", f"Save in this folder as {name}?",
                        parent=parent, default="yes",
                    ):
                        folder = path.parent
                        continue
                    path = path.with_name(name)
                    check_writable(path, self.project.root)
                    record = dict(record, project_context=identity)
                write_text(path, json.dumps(record), replace=False)
            except FileExistsError:
                tkinter.messagebox.showinfo("Sequence already exists",
                                            "Choose the next available filename.", parent=parent)
                folder = path.parent
                continue
            except ValueError as error:
                tkinter.messagebox.showerror("Choose another save location", str(error), parent=parent)
                continue
            except (OSError, RuntimeError) as error:
                tkinter.messagebox.showerror("Cannot save session", str(error), parent=parent)
                return False
            self._pending_rater = ""
            self._commit_path(path, record)
            return True

    def _commit_path(self, path, record):
        self.session_path = path
        self._saved_record = deepcopy(record)
        if "project_context" in record:
            self.application.container["project_context"] = deepcopy(record["project_context"])
        self.data_file.set(str(path))
        self.save_as_button.configure(state="normal")

    def change_color(self, event):
        colortuple = askcolor()
        # print colortuple
        self.configure(background=colortuple[1])
        self.code_label.configure(background=colortuple[1])
        self.media_label.configure(background=colortuple[1])
        self.data_label.configure(background=colortuple[1])
        self.directory_label.configure(background=colortuple[1])
        self.directory_msg.configure(background=colortuple[1])
        self.detach_check.configure(background=colortuple[1])
