User Guide
==========

The Encoder lets you apply labels to behaviours as you watch a recording.
A coding scheme defines what each label means and when observers should use
it. For guidance on designing a scheme, see the research guidelines for
`systematic coding of observed human behaviour <https://link.springer.com/article/10.1007/s11135-024-01969-9>`_.
The Analyser uses the `Scyseq library <https://scyseq-tools.github.io/scyseq/>`_
to analyse the resulting sequences.

Installation
------------

For the Windows and Ubuntu desktop apps, follow the
`download and launch instructions <https://github.com/scyseq-tools/scyseqtools#download-and-open-an-app>`_.
The desktop Encoder includes the Python bindings for VLC and MPV. Install each
player's native library separately before selecting it in the Encoder.

- On Windows, install 64-bit VLC in ``C:\Program Files\VideoLAN\VLC`` for VLC.
  For MPV, add the directory containing the 64-bit ``libmpv-2.dll`` or
  ``mpv-2.dll`` to ``PATH`` and restart the Encoder.
  `MPV binding requirements <https://github.com/jaseg/python-mpv#requirements>`_
- On Ubuntu 22.04, install ``libmediainfo0v5`` and the libraries for the players
  you use. Run ``sudo apt install vlc`` for VLC or ``sudo apt install libmpv1``
  for MPV. `Ubuntu libmpv1 package <https://packages.ubuntu.com/jammy/libmpv1>`_

If you use a Python environment with Tk support, you can install both apps with:

.. code-block:: bash

   python -m pip install scyseqtools

To include the MPV binding in a Python installation, run
``python -m pip install "scyseqtools[mpv]"`` and install libmpv as above.

Encoder Guide
-------------

Open the extracted Encoder app. For a Python installation, run ``scyseq-encoder``.

The encoder opens directly to the home screen. Choose a task or close the
window to exit. You can browse for existing files immediately.

For a graphical version of the encoder workflow, open the
:ref:`encoder-workflow-flowchart` on the flowcharts page.

Project Setup
^^^^^^^^^^^^^

Choose **Open Project…** on the home screen and select the main project folder.
If the folder has no ``project-desc.json``, the Encoder offers the same setup
form as **New Project…**. Confirm the project name and any participant and
session folder mappings. You can add a rater folder here or let the Encoder assign one
on the first record. The Encoder assigns each mapping an ID and remembers the
project across launches. Use **Project Details…** to edit the mappings or
relink a renamed folder while keeping its ID.

Recordings go under ``media/<participant>/<session>/`` and are shared by the
session's raters. The Encoder can copy a selected recording there when you
start a session. Shared codebooks go in
``codebooks/<participant>/<session>/`` and coded sequences go in
``data/<participant>/<session>/<rater>/`` by default. Output folders are created
when saving. When a folder is missing, the picker starts at the nearest
existing folder. Return to the home screen to open a different project or
choose **Close Project** to work with standalone files.

Define a Code
^^^^^^^^^^^^^

On the encoder home screen, click **Define a new code**.

Enter the project *Name* and *Description*. For a managed project, select
the *Participant* and *Session* at the top of the form. These fields are
shared when you switch coding tabs. Each tab keeps its own draft.

**Discontinuous coding** opens by default.

1. In *Specifications*, enter the *Sampling interval* in seconds.
2. In *Coding definitions*, enter each *Code name* and its *List of items*,
   then click **Record**. For example, a ``movement`` code might use items
   such as ``small`` and ``large``.
3. In *Recording sites*, enter each *Recording site*, select the relevant
   *Available codes*, then click **Record**.
4. Click **Save code** to open **Save As**. You can choose another folder
   and edit the suggested filename.

The Encoder saves the ``.jod`` code file and its matching ``.html`` report.
It returns to the home screen unless a continuous draft is still open.

On the **Continuous coding** tab, enter a code name and use **Add item** for
each behavior. Choose **State** for an interval with a start and end, or
**Point event** for a single timestamp. Click **Record code** to add the
definition to the draft. In *Subjects*, name the person or role, check the
codes to use, then click **Add subject**. Use **Edit** beside a summary
table to change a definition or its assignments.

**Save code** validates the continuous draft. Continuous codebook files are
unavailable during this phase, and the draft stays open in the Encoder.

New Session
^^^^^^^^^^^

On the home screen, click **Start a new session**.

1. In **Information**, choose **VLC** or **MPV** under **Player**. Select a
   **Participant** and **Session** for a project, then click **Load** beside
   *Media file*. Selecting a recording from a mapped project
   folder can also fill in the participant and session. For a recording outside
   the selected session, **Copy to session** creates any missing media folders
   and opens the project copy. If a different recording has the same name,
   confirm the proposed numbered filename to keep both. For a recording in
   another mapped session, **Use file’s session** switches to that session.
   **Use standalone** opens the original file and codes it as a standalone
   recording. Choose the rater after loading if needed. To change the
   participant or session after loading, return to the main menu and start a
   new session.
2. Click **Load** in the *Code file* row and select the ``.jod`` code file,
   normally from the session folder under ``codebooks/``.
3. Use **Play/Pause**, **Forward**, and **Back** to navigate the media.
4. If you need fixed playback steps, enable **By period of** and enter the
   number of seconds.
5. Type your name in **Rater** in the Coding framework, or select an existing
   rater in **Information** to fill in the name. Click **Start processing**.
6. Select one item for each displayed code, click **Record**, and repeat the
   play, code, record cycle.

To edit previous codes, click **Back** to reach the desired segment, restart the
video if needed, correct the selected items, and click **Record**.

The saved project sequence refers to the recording in the session media folder.
The first **Record** finds or registers the rater, creates any missing
folders, and opens **Save As** with a name such as
``P001_S001_R001_seq-001.cdx``. A returning rater keeps the same project-wide
ID and folder name. A new take for the same session uses the next sequence
number. The session's ``rater-map.json`` shows each assigned rater's name,
ID, and folder. The Encoder may ask you to confirm the folder when it finds
the name in older sequence files.

You can choose another save folder outside protected media. Cancelling keeps
your selections and comment ready to retry. Later records update the same
session file. **Save As…** beside
**Data file** creates a numbered copy of the last recorded state and makes it
active for later records.

Resume Session
^^^^^^^^^^^^^^

On the home screen, click **Retrieve a session**.

1. Choose **VLC** or **MPV** under **Player**, then click **Load** in the
   *Data file* row. Either player can open the same ``.cdx`` file.
2. Select the desired ``.cdx`` session file wherever you saved it.
3. Click **Start processing**.
4. Confirm the rater name, or enter it when the file has no registered name.

The Encoder restores the media, codebook, comments, and recorded steps. If a
required source moved, select its current location when prompted. Each new
record updates the opened ``.cdx`` path, including after opening a renamed file.
If the folder and stored project identity disagree, the Encoder offers to open
the file as standalone and preserves its stored identity.

.. _encoder-settings:

Encoder Configuration
^^^^^^^^^^^^^^^^^^^^^

On first run, the Encoder creates a personal ``config.ini``. A separate
``cwdfile.ini`` remembers the last project folder. The default locations are:

.. list-table::
   :header-rows: 1

   * - System
     - Personal settings
     - Last project folder
   * - Windows
     - ``%APPDATA%\ScySeqTools\Encoder\config.ini``
     - ``%APPDATA%\ScySeqTools\Encoder\cwdfile.ini``
   * - Ubuntu/Linux
     - ``~/.config/ScySeqTools/Encoder/config.ini``
     - ``~/.local/state/ScySeqTools/Encoder/cwdfile.ini``

The Encoder starts with its bundled defaults, then applies your personal
settings. When you start a workflow, settings in the open project's
``config.ini`` take precedence.

**Player** locks when the media opens or the session is restored. If loading
fails, you can choose the other player and try again. The Encoder remembers
the last player you selected and successfully used across projects and launches.
It stores the choice in ``encoder-player`` alongside ``cwdfile.ini``. Until a
choice is saved, ``[playercontrol]`` → ``backend`` in project or personal
``config.ini`` sets the default. The bundled default is VLC.

In **Start a new session** and **Retrieve a session**, use **Detach windows**
in *Information* at any time. Check it to move Control, Coding framework, and
Video into separate windows as you load them. Clear it to bring them together
with Information. Audio-only media uses just the controls. You can switch
while playing a clip or entering an observation and continue where you were.

The encoder remembers your choice for future sessions and launches. Before
your first checkbox change, it uses ``encoder_layout`` from your personal or
project ``config.ini``. The bundled setting is ``detached``. For example, to
start with a single window:

.. code-block:: ini

   [application]
   encoder_layout = embedded


Analysis Guide
--------------

Open the extracted Analyser app. For a Python installation, run ``scyseq-analyser``.

You can close the analyser with **Quit** on the *Configuration* tab or the
window's close button without selecting a folder. Cancelling **Choose project
directory** returns to the analyser and preserves the current selection.

For a graphical version of loading data, choosing an analysis, and saving
outputs, open the :ref:`analyser-workflow-flowchart` on the flowcharts page.

Analysis Workflow
^^^^^^^^^^^^^^^^^

1. Click **Choose project directory** and select the Encoder project folder.
   The Analyser automatically opens its ``data/`` subfolder. You can also
   select ``data/`` directly, a recording folder inside it, or a folder of
   standalone ``.cdx`` files.
2. In *Available files*, browse the expanded folder tree, typically participant,
   session, and rater. Use the arrows to collapse or reopen folders. Click a
   filename to preview it, and check the files you want to analyse. Collapsing
   a folder keeps its files checked.
3. Click **Load checked files**. The *Loaded files* list shows paths relative to
   the recording folder and its heading shows the count. Check files in this
   list and click **Remove selected** to remove them.
4. Choose an analysis tab and select the required sites, codes, sequences, and
   parameters.
5. Click the tab's **Compute** or **Launch** button.
6. Choose the output folder when prompted.

The Analyser creates or uses an ``analyzer_files/`` folder next to the
recording folder. When you select an Encoder project, ``analyzer_files/`` is
inside the project, next to ``data/``. Analysis tabs that prompt for an output
folder propose a subfolder inside ``analyzer_files/``.

Analysis Tabs
^^^^^^^^^^^^^

Use these tabs according to the output you need:

* **Visualizations** shows a graph for the selected recording tracks. Choose
  a graph type and click **View graph** to pan or zoom inside the tab. Click
  **Export** to save an SVG and its HTML report.
* **Kappa** computes agreement for each selected file pair, site, and code.
  Select the sites and codes, then click **Compute kappa**. By default the
  tab matches complete observations by their media intervals and exports
  the wide CSV table. Select a comparison row to see its label-by-label heatmap.
  When several streams were compared, choose the site and code above the
  chart. Each cell counts samples, with the two filenames identifying the axes.
* **Statistics** summarizes sequence length and label frequencies. Load the
  recordings you want to analyse, click one or more *Site → Code* rows, then
  click **Compute statistics**. Select a result row to see the observation
  count and percentage bars for that recording and track. A frequency of
  0.75 corresponds to 75% of observations in the chart.
* **Synchronization** computes synchronization likelihood, mutual information,
  and signed direction. In **Source** and **Target**, choose a site and then
  a code. The sites must differ and the codes can differ as well. The Analyser
  compares the two tracks within each loaded recording and writes one CSV row
  per file, identifying both sites and codes. Each comparison needs two or
  more paired observations. Recordings without timestamps use observation order.
* **Mutual Information** computes mutual information between two selected
  sequences. **View contributions** displays a graph on the Visualizations tab.
* **Complexity** computes normalized Lempel-Ziv complexity for one selected
  sequence.
* **Transition Probability** computes transition probabilities for one selected
  sequence and a step value.
* **Influence Probability** estimates the probability of a future target state
  given the current source state. Choose a different site for **Source** and
  **Target**, then choose a code for each site. **Lag (samples)** defaults to
  1 and must be a positive whole number smaller than the paired sample count
  in every loaded recording. With 500 ms between samples, lag 2 checks the
  target one second later. The Analyser pairs aligned samples within each CDX
  and exports source states as rows and future target states as columns. Each
  result identifies the recording, both tracks and the lag. The output filenames
  include the tracks in source-to-target order and the lag. A source state with
  no eligible observations has ``nan`` probabilities.
* **Join** combines two selected sequences and saves recoded ``.cdx`` output.
* **Change Code** recodes one selected sequence using a new code name,
  correspondence values, and alphabet labels.

Table-style analyses save ``.csv`` files. Recoding analyses such as **Join**
and **Change Code** save ``.cdx`` files that can be reused in later analyser
workflows.

Statistics saves one CSV per recording and track, plus a combined CSV for the
current selection. Individual filenames include the participant, session,
rater, take number, site, and code when available. Legacy recordings use their
relative source path for identification. The combined CSV has one row per
source file, site, code, and state. Each row gives the source path, available
recording IDs, observation count, and frequency. Running the same selection
again proposes the same names, so the save dialog lets you replace or rename
existing files.

Reviewing and exporting results
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Kappa and Statistics show the latest calculation in the tab before opening
the output-folder chooser. Select a row with the mouse or arrow keys to
change the chart. On analysis tabs, cancelling the chooser keeps the latest
calculation marked **Not exported**. Use **Export** to save it later.

Every export includes a printable HTML report that you can open in your
browser with **Open report**. Keep the SVG next to its report to display the
graph. Join and Change Code reports list the saved CDX files. Use **Export
again** to save the same result to another destination, and **Open output
folder** to see the saved files. You can retry a failed export.

Default filenames distinguish different recording selections and analysis
settings. For example, Influence Probability includes Source and Target in
order and the lag in samples. A short identifier keeps defaults distinct when
labels or source filenames look alike.

Closing the app or replacing a pending Kappa or Statistics run offers to
export, discard, or cancel.

Sample-based Cohen's kappa
^^^^^^^^^^^^^^^^^^^^^^^^^^

Select files whose stored media paths refer to the same recording. If the
paths differ, the Analyser can verify them when both media files are accessible
and their contents match. Each CDX label describes the interval from its start
timestamp up to the next boundary. A stream with ``N`` labels requires
``N + 1`` finite, strictly increasing media timestamps in milliseconds.

Kappa compares complete intervals with matching start and end boundaries.
If recording ranges differ, the confirmation shows the overlap and the interval
that will be used for each affected pair. An observation cut by the edge of an
overlap can be omitted when the remaining observations match exactly. Different
sampling periods, incompatible grids, and pairs with no usable overlap stop
sample-based Kappa. The result details and HTML report record the source ranges,
the overlap, the compared interval, and the sample count for each site and code.

When all selected files lack complete timestamps, the Analyser can offer legacy
index-based Kappa. Proceed only if you can confirm that the observers coded the
same intervals in the same order. The export filename and report identify this
comparison as index-based.

Duration-weighted Cohen's kappa
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Choose **Use duration-weighted Kappa** to measure agreement by elapsed media
time. The two streams can have different sampling grids when both sets of
timestamps define complete observation intervals on the verified media clock.

Strict kappa uses the intersection of the two observation windows on the
original clock. Within that window each label pair contributes its duration
to a contingency table. Observed agreement is the diagonal duration divided
by the compared duration. Expected agreement is the sum, over labels, of
the products of the two observers' proportions of time in that label.
Kappa is (observed − expected) / (1 − expected). The Analyser requires a
positive overlap. Expected agreement of one yields **N/A** and an explanation.

**Timestamp tolerance (ms)** defaults to zero. A positive value requests
SCYSEQ's boundary-tolerance variant alongside the strict result. Tolerance
is the maximum allowed difference between matched annotation boundaries.
Clock synchronization is a separate operation.

#. Merge consecutive identical labels into behavioural runs for transition
   detection. For each genuine transition inside the shared window, find
   transitions with the same before and after labels within the tolerance,
   including its upper limit.
#. Credit only mutually unique, ordered pairs. Ambiguous, crossing, or
   overlapping candidate spans keep their strict scores. The span between
   a matched pair must contain exactly those two changes. Recording-window
   boundaries and intervals containing additional changes receive no credit.
#. In a copy of the duration table, transfer the disagreement between the
   paired boundaries equally to the diagonal cells of the preceding and
   following behaviours. Recalculate observed and expected agreement using
   this adjusted table. This preserves total duration and both source files.

For example, on a four-second recording both observers change from silent to
speaking, one at 2000 ms and the other at 2080 ms. Strict kappa is 0.960.
With a 100 ms tolerance, 80 ms receives credit (40 ms per diagonal cell) and
adjusted kappa is 1. With the second boundary at 2120 ms, strict and adjusted
kappa are both 0.940 and credited disagreement is zero.

.. figure:: illustrations/analyser-time-aligned-kappa.png
   :alt: Two speech tracks with an 80 ms difference between their transitions and a red disagreement strip.
   :width: 100%

   The tracks show the original annotation boundaries. The summary reports
   how much of their disagreement received credit at the chosen tolerance.

A nonzero constant translation of either the entire sample grid or the whole
matching sequence of at least two behavioural transitions flags a possible
clock offset. A later observation window can produce the same pattern.
The tab retains strict kappa and withholds adjustment for that comparison.
A separate advisory appears when tolerance reaches half the shortest original
run intersecting the window. This conservative heuristic flags settings at
which brief events deserve closer inspection.

The results table and semicolon-delimited ``*_time_aligned_<tolerance>ms.csv``
export show one row per pair, site, and code. Inspect the shared start, end,
compared duration, strict disagreement, credited duration, and warnings
alongside the scores. Select a row to display the two recording tracks
over their shared interval. The red strip marks disagreement on the original
clock, including time later credited by the tolerance calculation. Use
**Zoom in**, **Zoom out**, **Earlier**, and **Later** to inspect a short change.
Subtract credited duration from strict disagreement
to obtain remaining disagreement. For background on time-based and event-based
agreement, see `Bakeman, Quera & Gnisci (2009)
<https://doi.org/10.3758/BRM.41.1.137>`_.


Practical Tips
^^^^^^^^^^^^^^

* Always verify your folder organization before running an analysis.
* Use consistent file names to make results easier to read.
* Regularly back up your original data.
