"""Home screen for the encoder."""

import ttkbootstrap as ttk


class EncoderHome(ttk.Frame):
    """Choose an encoder task from the home screen."""

    def __init__(self, master):
        super().__init__(master, padding=("24p", "20p"))
        heading = ttk.Label(self, text="scyseqtools", style="Title.TLabel")
        heading.grid(row=0, column=0, sticky="w", pady=(0, "14p"))

        project = ttk.LabelFrame(self, text="Project", style="Section.TLabelframe", padding="8p")
        project.grid(row=1, column=0, sticky="ew", pady=(0, "10p"))
        self.project_status = ttk.Label(project, wraplength=400, justify="left")
        self.project_status.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, "6p"))
        self.open_project = ttk.Button(project, text="Open Project…", command=master.open_project)
        self.open_project.grid(row=1, column=0, padx=2)
        ttk.Button(project, text="New Project…", command=lambda: master.open_project(new=True)).grid(
            row=1, column=1, padx=2)
        self.details = ttk.Button(project, text="Project Details…", command=master.edit_project)
        self.details.grid(row=1, column=2, padx=2)
        self.close_project = ttk.Button(project, text="Close Project", command=master.close_project)
        self.close_project.grid(row=1, column=3, padx=2)
        actions = (
            ("Define a new code", master.new_code, "primary outline"),
            ("Start a new session", master.start_session, "primary"),
            ("Retrieve a session", master.retrieve_session, "primary outline"),
        )
        self.buttons = []
        for row, (label, command, bootstyle) in enumerate(actions, start=2):
            button = ttk.Button(self, text=label, command=command, width=22,
                                bootstyle=bootstyle)
            button.grid(row=row, column=0, sticky="ew", pady=("5p", 0), ipady="3p")
            self.buttons.append(button)
        self.update_project()

    def update_project(self):
        project = self.master.project
        self.project_status.configure(text=f"{project.spec['name']}\n{project.root}"
                                      if project else "Standalone")
        for button in (self.details, self.close_project):
            button.configure(state="normal" if project else "disabled")

    def show(self):
        self.master.grid_anchor("center")
        self.grid(row=0, column=0)
        self.open_project.focus_set()

    def hide(self):
        self.grid_remove()
        self.master.grid_anchor("nw")
