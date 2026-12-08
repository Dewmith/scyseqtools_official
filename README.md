<h1 align="center">ScySeqTools</h1>

<p align="center">
  <a href="https://www.sphinx-doc.org/"><img src="https://img.shields.io/badge/docs-Sphinx-blue" alt="docs: Sphinx"></a>
  <a href="https://docs.pytest.org/"><img src="https://img.shields.io/badge/tests-pytest-blue" alt="tests: pytest"></a>
  <a href="https://hatch.pypa.io/latest/"><img src="https://img.shields.io/badge/project-Hatch-blue" alt="project: Hatch"></a>
  <a href="https://docs.python.org/3/library/doctest.html"><img src="https://img.shields.io/badge/tests-doctest-blue" alt="tests: doctest"></a>
</p>

ScySeqTools provides desktop applications for researchers and observers who
study behaviour using recordings. It helps turn recorded observations into
structured data that can be saved, compared, and analysed to investigate
behavioural patterns.

In this context, **coding** means systematically assigning labels to observed
behaviours. Observers use a **coding scheme**: a defined set of categories and
rules describing what each label means and when to apply it. Clear definitions
help different observers apply the labels consistently. Recording these labels
over time creates a sequence of observations for analysis. This approach is
described in the research guidelines for
[systematic coding of observed human behaviour](https://link.springer.com/article/10.1007/s11135-024-01969-9).

ScySeqTools supports this workflow through two graphical applications. The
**Encoder** lets you define your labels and record observations while reviewing
media. The **Analyser** works with the resulting coded sequences to summarise
label frequencies, examine transitions and relationships between sequences, and
assess agreement between observers. No programming is required to use the apps.

If you already have coded sessions (`.cdx` files), you can
start with the Analyser.

**[Download the apps for Windows or Ubuntu](https://github.com/scyseq-tools/scyseqtools/releases/latest)**

## Download and open an app

Under **Assets** on the release page, download the archive for each app you
want. Both apps include Python. In the filenames below, `<version>` stands for
the version shown on the release page.

| Your computer | Encoder download | Analyser download |
| --- | --- | --- |
| Windows, 64-bit Intel/AMD | `ScySeqTools-Encoder-windows-x64-<version>.zip` | `ScySeqTools-Analyser-windows-x64-<version>.zip` |
| Ubuntu, 64-bit Intel/AMD (built on 22.04) | `ScySeqTools-Encoder-ubuntu-22.04-x64-<version>.tar.gz` | `ScySeqTools-Analyser-ubuntu-22.04-x64-<version>.tar.gz` |

**Windows**

1. For VLC playback in the Encoder, install 64-bit VLC in `C:\Program Files\VideoLAN\VLC`. For MPV, install a 64-bit libmpv build, add the folder containing `libmpv-2.dll` or `mpv-2.dll` to `PATH`, then launch the Encoder. [VLC for Windows](https://www.videolan.org/vlc/download-windows.html) · [MPV builds](https://mpv.io/installation/)
2. Right-click the downloaded ZIP and choose **Extract All**.
3. In the extracted folder, double-click `ScySeq Encoder <version>.exe` or `ScySeq Analyser <version>.exe`. Windows may hide the `.exe` ending.

**Ubuntu**

1. For the Encoder on Ubuntu 22.04, run `sudo apt install vlc libmediainfo0v5` for VLC playback or `sudo apt install libmpv1 libmediainfo0v5` for MPV. [Ubuntu libmpv1 package](https://packages.ubuntu.com/jammy/libmpv1)
2. Right-click the downloaded archive and choose **Extract Here**.
3. Open a terminal in the extracted folder. Type `./scyseq-encoder-` or `./scyseq-analyser-`, press **Tab** to complete the versioned filename, then press **Enter**. If you see “Permission denied”, open the file’s **Properties → Permissions**, enable **Allow executing file as program**, and try again.

## Your first project

### 1. Open the Encoder

In this example, you’ll watch a participant and record whether they move during
each two-second interval. You can follow along with your own short recording.
Open the Encoder, choose **New Project…**, and select the project folder. In
**Folder mappings**, add `Participant 1` and its `Session 1`.
Click **Save Project**. Put your recording in
`media/Participant 1/Session 1/`, then choose **Define a new code**.

### 2. Define the labels and who they apply to

1. Under **Project**, enter `Movement study` as the **Name** and describe what you’ll observe. Check **Regular sampling** and enter `2` in **Interval** for two-second observations.
2. Under **Coding definitions**, enter `movement` in **Code name** and `still, moving` in **List of items**. Click **Record** on that row. You’ll see `movement = still / moving` under **Recorded codes**.
3. Under **Recording sites**, enter `Participant` in **Recording site**, select `movement` under **Available codes**, and click **Record** on that row. Check that **Recorded sites** shows `Participant = movement`.
4. Select the participant and session at the top of the form. Click **Save code** and save the definition as `movement.jod` in the suggested codebook folder. The Encoder returns to the home screen.

![Completed definition showing a two-second interval, the still and moving labels, and the movement code assigned to Participant.](docs/source/illustrations/encoder-define-labels.png)

### 3. Load the recording and start a session

Choose **Start a new session**. In **Information**, select **VLC** or **MPV**
under **Player**, then click **Load** beside **Media file** and open your
recording. Click **Load** beside **Code file**
and open `movement.jod`. The media folder fills in the participant and session.
Enter your name in **Rater** in the Coding framework and click **Start
processing**. To record a new take as a registered rater, select that rater in
**Information** to fill in the name.

![Information window with movement.mp4 and movement.jod loaded, the Data file row empty, and Detach windows checked.](docs/source/illustrations/encoder-load-session.png)

### 4. Watch an interval and record what you saw

Clear **Detach windows** in **Information** to bring the video, playback controls,
and labels into one window as shown below. Click **Play/Pause** to watch the first
two seconds. When playback pauses, choose **moving** if the participant moved
during that interval, or **still** if they stayed still. Your choice appears below
the two labels. Click **Record** to save it.

On the first record, accept `P001_S001_R001_seq-001.cdx` in the suggested
`data/Participant 1/Session 1/Rater 1/` folder. The session's
`rater-map.json` shows which name goes with each rater ID and folder.
For each following interval, click **Play/Pause**, choose
a label, and click **Record** to update the same file. Use **Save As…** beside
**Data file** to create a numbered copy and continue coding it.

![Encoder paused at 2.000 seconds with moving selected under Participant and the Record button beside the labels.](docs/source/illustrations/encoder-record-observation.png)

### 5. Reopen a saved session

Choose **Back to main menu**, confirm, then choose **Retrieve a session**.
Choose a **Player**, then click **Load** beside **Data file** and open
`P001_S001_R001_seq-001.cdx`. If the
recording has moved, choose its current location when prompted. Click
**Start processing** to see your last recorded label, then click **Play/Pause**
to observe the next interval.

![Retrieve a session with Load enabled beside Data file, ready to open the saved .cdx session.](docs/source/illustrations/encoder-retrieve-session.png)

### See your results in the Analyser

In the Analyser, click **Choose project directory** and select your Encoder project. The Analyser lists recordings from its `data/` folder. For standalone `.cdx` files, select the folder that contains them. Check your recordings under **Available files** and click **Load checked files**. Open **Statistics**, choose your site and code, and click **Compute statistics**. Select a file in the results table to see its label frequencies and sample count. Choose an output folder to save the CSV and printable HTML report, or cancel to keep exploring the result in the app.

For other analyses and Encoder settings, read the [full user guide](https://scyseq-tools.github.io/scyseqtools/userguide.html).
If you need help, include your operating system, app version, and what happened in the [issue tracker](https://github.com/scyseq-tools/scyseqtools/issues).
