"""
Module / application to produce a .jod/.cod file which specifies
- codes with associated symbols
- recording sites with associated codes
"""

import re
from pathlib import Path
import json
import math
import tkinter
import tkinter.messagebox
import tkinter.filedialog

from functools import partial
from datetime import datetime

import ttkbootstrap as ttk

import scyseqtools.encoder.utils as U
from scyseqtools.encoder.project import JOD_FILETYPES, check_writable
from scyseqtools.encoder.projectdialog import ProjectSelectors
import scyseqtools.encoder.htmlreport as H

VERSION = '0.9'

ITEMSEP = " |,|-|;|:|/|'|\"" 
# Caution: «'» is very important to parse the code associated with site.

class NewCode(ttk.Frame):
    """
    The main frame for coding framework definition.
    """

    def __init__(self, parent):
        super().__init__(parent, padding=(10, 4, 10, 10))
        self.application = parent
        self.columnconfigure(0, weight=1)
        if parent.project:
            self.project_session = ProjectSelectors(self, parent.project, parent.recent_selection(),
                                                    raters=False)
            self.project_session.grid(sticky="ew", pady=(0, 5))

        # Project
        projectframe = ttk.LabelFrame(self, text="Project", style="Section.TLabelframe", padding=8)
        projectframe.grid(sticky=U.sticky_all, pady=(0, 8))
        projectframe.columnconfigure(2, weight=1)

        self.project_name = tkinter.StringVar()

        name_label = ttk.Label(projectframe, text='Name: ')
        name_label.grid(row=0, column=0, padx=(0, 6), sticky='w')
        self.name_entry = ttk.Entry(projectframe, textvariable=self.project_name)
        self.name_entry.grid(row=0, column=2, sticky='ew', pady=(0, 4))

        description_label = ttk.Label(projectframe, text='Description: ')
        description_label.grid(row=1, column=0, padx=(0, 6), sticky='nw')
        self.description_text = ttk.Text(projectframe, height=4, width=56, wrap='word')
        self.description_text.grid(row=1, column=2, sticky=tkinter.EW)

        # specifications
        specframe = ttk.LabelFrame(self, text='Specifications', style='Section.TLabelframe', padding=8)
        specframe.grid(sticky=U.sticky_all, pady=(0, 8))

        self.regular = tkinter.BooleanVar()
        self.regular.set(False)
        self.period = tkinter.StringVar()

        reg_check = ttk.Checkbutton(specframe, text='Regular sampling', variable=self.regular,
                                    onvalue=True, offvalue=False, command=self.toggle_specs)
        reg_check.grid(row=0, column=0)
        period_label = ttk.Label(specframe, text='Interval: ')
        period_label.grid(row=0, column=2, padx=(12, 0))
        self.period_entry = ttk.Entry(specframe, textvariable=self.period, width=8,
                                      state=tkinter.DISABLED)
        self.period_entry.grid(row=0, column=3)
        unit = ttk.Label(specframe, text='Seconds')
        unit.grid(row=0, column=4, padx=(6, 0))
        sampling_hint = ttk.Label(
            specframe, justify=tkinter.LEFT, wraplength='240p',
            text='For fixed intervals, check Regular sampling. Enter 2 to sample every 2 seconds.',
        )
        sampling_hint.grid(row=0, column=5, sticky=tkinter.W, padx='4p')

        # codes
        codeframe = ttk.LabelFrame(self, text='Coding definitions', style='Section.TLabelframe', padding=8)
        codeframe.grid(sticky=U.sticky_all, pady=(0, 8))

        self.tmpcode = tkinter.StringVar()
        self.tmpitems = tkinter.StringVar()
        self.codes_container = {}

        cname = ttk.Label(codeframe, text='Code name: ')
        cname.grid(row=0, column=0)
        centry = ttk.Entry(codeframe, textvariable=self.tmpcode, width=15)
        centry.grid(row=0, column=1)
        itemlabel = ttk.Label(codeframe, text='List of items: ')
        itemlabel.grid(row=0, column=2, padx=(8, 0))
        itementry = ttk.Entry(codeframe, textvariable=self.tmpitems, width=20)
        itementry.grid(row=0, column=3)
        code_button = ttk.Button(codeframe, text='Record', command=self.record_code,
                                 bootstyle='primary outline')
        code_button.grid(row=0, column=5, sticky=tkinter.E, padx=(6, 0))
        code_hint = ttk.Label(
            codeframe, justify=tkinter.LEFT, wraplength='180p',
            text='Name the code (e.g. movement). Separate its items with commas '
                 '(e.g. still, moving), then click Record.',
        )
        code_hint.grid(row=0, column=6, sticky=tkinter.W, padx='4p')

        self.recorded_codes = ttk.LabelFrame(codeframe, text='Recorded codes', padding=4)
        self.recorded_codes.grid(row=1, column=0, columnspan=7, sticky=U.sticky_all, pady=(6, 0))

        # sites
        siteframe = ttk.LabelFrame(self, text='Recording sites', style='Section.TLabelframe', padding=8)
        siteframe.grid(sticky=U.sticky_all, pady=(0, 8))

        self.listcode = tkinter.StringVar()
        self.tmpsite = tkinter.StringVar()
        self.sites_container = {}

        sitename = ttk.Label(siteframe, text='Recording site: ')
        sitename.grid(row=0, column=0, sticky=tkinter.N)
        siteentry = ttk.Entry(siteframe, textvariable=self.tmpsite, width=16)
        siteentry.grid(row=0, column=1, sticky=tkinter.N)
        codelabel = ttk.Label(siteframe, text='Available codes : ')
        codelabel.grid(row=0, column=2, sticky=(tkinter.N, tkinter.W), padx=(8, 0))
        yscroll = ttk.Scrollbar(siteframe, orient=tkinter.VERTICAL)
        yscroll.grid(row=0, column=4,
                     sticky=(tkinter.N, tkinter.S, tkinter.W))
        self.codelist = ttk.Listbox(siteframe, listvariable=self.listcode,
                                   selectmode=tkinter.MULTIPLE, height=5, width=15,
                                   yscrollcommand=yscroll.set)
        self.codelist.grid(row=0, column=3, sticky=(tkinter.N, tkinter.E))
        yscroll['command'] = self.codelist.yview
        site_button = ttk.Button(siteframe, text='Record', command=self.record_site,
                                 bootstyle='primary outline')
        site_button.grid(row=0, column=5, sticky=(tkinter.N, tkinter.E), padx=(6, 0))
        site_hint = ttk.Label(
            siteframe, justify=tkinter.LEFT, wraplength='164p',
            text='Name the site (e.g. Participant). Select one or more entries '
                 'in Available codes, then click Record.',
        )
        site_hint.grid(row=0, column=6, sticky=tkinter.NW, padx='4p')
        self.recorded_sites = ttk.LabelFrame(siteframe, text='Recorded sites', padding=4)
        self.recorded_sites.grid(row=1, column=0, columnspan=7, sticky=U.sticky_all, pady=(6, 0))

        # save all specs
        savebutton = ttk.Button(self, text='Save code', command=self.record_all, bootstyle='primary')
        savebutton.grid(sticky='e')

    def has_input(self):
        """Whether returning home would discard a code definition in progress."""
        return any((self.project_name.get(), self.description_text.get("1.0", "end-1c"),
                    self.regular.get(), self.period.get(), self.tmpcode.get(),
                    self.tmpitems.get(), self.tmpsite.get(), self.codes_container,
                    self.sites_container))

    def focus_first_field(self):
        """
        Put keyboard focus on the first editable field in the form.
        """
        U.focus_widget(self.name_entry)

    def toggle_specs(self):
        """
        Toggle the specifications between regular and continuous coding
        """
        if self.regular.get():
            self.period_entry.configure(state=tkinter.NORMAL)
        else:
            self.period.set('')
            self.period_entry.configure(state=tkinter.DISABLED)

    def record_code(self):
        """
        Saves the code name with its associated symbols
        """
        name = self.tmpcode.get().strip()
        items = self.tmpitems.get().strip()

        if name == '' or items == '':
            tkinter.messagebox.showinfo('Bad code',
                                        'You cannot record empty codes')
        elif name in self.codes_container:
            tkinter.messagebox.showinfo('Bad code',
                                        'Code name already exists')
        else:
            # split items according to chars in ITEMSEP
            listofitems = [s for s in re.split(ITEMSEP, items) if s != '']
            self.codes_container.update({name: listofitems})
# pylint / unused variable 'rec'
#            rec = RecordedCode(self,  # application
            RecordedCode(self,  # application
                               name, listofitems,
                               len(self.codes_container))
            self.tmpcode.set('')
            self.tmpitems.set('')
            self.listcode.set(' '.join(list(self.codes_container.keys())))

    def record_site(self):
        """
        Record the site name and its associated codes
        """
        site_name = self.tmpsite.get()
        selected_codes = self.codelist.curselection()
        list_of_codes = self.listcode.get()
        print('list of codes 1:', list_of_codes, type(list_of_codes))
        if len(selected_codes) == 0:
            tkinter.messagebox.showinfo('Bad selection',
                                        'You should select at least one code.')
        elif site_name == '':
            tkinter.messagebox.showinfo('Bad selection',
                                        'You should give a site name.')
        else:
            # list_of_codes = [c for c in re.split("\(|,|'| |\)", list_of_codes) if c!='']
            list_of_codes = [c for c in re.split(ITEMSEP, list_of_codes[1:-1]) if c!='']
            print('list of codes 2:', list_of_codes)
            list_of_selected_codes = [list_of_codes[i] for i in selected_codes]
            self.sites_container.update({site_name: list_of_selected_codes})
# pylint / unused variable 'site_rec'
#            site_rec = RecordedSite(self,
            RecordedSite(self, site_name, list_of_selected_codes,
                         len(self.sites_container))
            self.tmpsite.set('')
            for line in selected_codes:
                self.codelist.selection_clear(line)

    def record_all(self):
        """
        Validate the form, then save the encoding specification and HTML report.

        Report all validation errors together and keep the form open without
        creating directories or opening the save dialog when input is invalid.
        """
        project_name = self.project_name.get()
        description = self.description_text.get("1.0", "end-1c")
        regular = self.regular.get()
        validation_errors = []

        if not project_name.strip():
            validation_errors.append('Enter the name of the project.')
        if not description.strip():
            validation_errors.append('Enter the description of the project.')

        period = None
        if regular:
            try:
                period = float(self.period.get())
            except ValueError:
                period = None
            if period is None or not math.isfinite(period) or period <= 0:
                validation_errors.append(
                    'Enter a numeric, finite period greater than zero seconds.'
                )

        if not self.codes_container:
            validation_errors.append('Enter at least one code.')
        if not self.sites_container:
            validation_errors.append('Enter at least one recording site.')

        if validation_errors:
            tkinter.messagebox.showerror(
                'Invalid coding framework', '\n'.join(validation_errors)
            )
            return

        all_specs = {
            'date': datetime.now().strftime('%c'),
            'version': VERSION,
            'project': project_name,
            'description': description,
            'period': period,
            'codes': self.codes_container,
            'sites': self.sites_container,
        }

        project = self.application.project
        folder = (self.application.prepare_output_folder("codebooks", self.project_session.get(), self)
                  if project else self.application.browse_folder())
        filename = tkinter.filedialog.asksaveasfilename(
            parent=self, initialdir=folder,
            initialfile=project_name + ".jod",
            defaultextension=".jod", filetypes=JOD_FILETYPES,
        )
        if not filename:
            return
        if not filename.lower().endswith(".jod"):
            filename += ".jod"
        all_specs["filename"] = filename
        html_report = H.to_html_report(all_specs)
        path = Path(filename)
        html_file = path.with_suffix(".html")
        try:
            root = project.root if project else None
            check_writable(path, root)
            check_writable(html_file, root)
            with path.open("w", encoding="utf-8") as datafile:
                json.dump(all_specs, datafile)
            with html_file.open("w", encoding="utf-8") as htmlfile:
                htmlfile.write(html_report)
        except (OSError, ValueError, RuntimeError) as error:
            tkinter.messagebox.showerror("Cannot save code", str(error), parent=self)
            return
        self.saved = True
        self.destroy()
        self.application.finish_new_code()

class RecordedCode(tkinter.Label):

    # def __init__(self, application, name, items, index):
    def __init__(self, application, name, items, index):

        parent = application.recorded_codes
        self.name = name

        codelabel = name + ' = ' + ' / '.join(items)
        self.label = ttk.Label(parent, text=codelabel)
        self.label.grid(column=1, row=index, padx=6, sticky='w')
        self.but = ttk.Button(parent, text='Delete', command=partial(self.delete, application))
        self.but.grid(column=0, row=index, pady=2, sticky='w')

    def delete(self, app):
        app.codes_container = {key:val
                        for key, val in app.codes_container.items() if key != self.name}
        app.listcode.set(' '.join(list(app.codes_container.keys())))
        self.label.destroy()
        self.but.destroy()

class RecordedSite(tkinter.Label):

    def __init__(self, application, name, items, index):

        parent = application.recorded_sites
        self.name = name

        sitelabel = name + ' = ' + ' | '.join(items)
        self.label = ttk.Label(parent, text=sitelabel)
        self.label.grid(column=1, row=index, padx=6, sticky='w')
        self.but = ttk.Button(parent, text='Delete', command=partial(self.delete, application))
        self.but.grid(column=0, row=index, pady=2, sticky='w')

    def delete(self, app):
        app.sites_container = {key:val
                        for key, val in app.sites_container.items() if key != self.name}
        self.label.destroy()
        self.but.destroy()

if __name__ == '__main__':

    win = tkinter.Tk()
    nc = NewCode(parent=win)
    win.mainloop()
