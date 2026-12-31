# study-explainer-video

A [Claude Code](https://claude.com/claude-code) skill that turns a paper (pdf) or lecture slides (pptx or pdf) into a narrated explainer video. It is for
students and researchers who want to watch a source before they read it, or instead of reading it.

![A chapter of the example video: a voice explains Table 1 while the rows it talks about light up](docs/player.gif)

A video is one HTML file that opens in any browser:

- a voice explains the source, with subtitles;
- the real tables, figures and slides are on screen, with a highlight on the row or cell the voice is talking about;
- numbers come with their page, so you can check them;
- pause questions stop the video until you have thought about the answer;
- a transcript in Markdown comes with it.

You choose the length: a short video that ends with a verdict (read, read partly or skip), or a full explanation of 12 to 18 minutes. For lectures, the skill can
also write a summary first.

**Example:** [`examples/hash-tables`](examples/hash-tables) holds a two-page document, the script Claude wrote for it and the finished video. GitHub shows
HTML files as code, so download [`explainer_en.html`](examples/hash-tables/explainer-video/explainer_en.html) and open it in a browser. The
[transcript](examples/hash-tables/explainer-video/explainer_en_transcript.md) can be read here.

## Installation

You need Claude Code and Python 3.10 or newer. In Claude Code:

```
/plugin marketplace add IsaakVervenne/study-explainer-video
/plugin install study-explainer-video@study-explainer-video
```

Run `/reload-plugins` or start a new session. The first time you ask for a video, Claude runs a setup script that installs five Python packages in
`~/.study-explainer-video/venv`. It changes nothing else on your system.

| | Needed for | Windows | macOS | Debian, Ubuntu |
|---|---|---|---|---|
| Python 3.10+ | everything | `winget install Python.Python.3.12` | `brew install python@3.12` | `sudo apt install python3 python3-venv` |
| LibreOffice | pptx files; a pdf works without it | `winget install TheDocumentFoundation.LibreOffice`, or use PowerPoint | `brew install --cask libreoffice` | `sudo apt install libreoffice-impress` |
| Chrome, Edge or Chromium | the check of the layout | Edge is already there | `brew install --cask google-chrome` | `sudo apt install chromium` (Ubuntu: install Chrome) |

A script that misses something says what it is and how to install it. To see what is there, ask Claude to "check the setup of study-explainer-video".

## First video

Open Claude Code in the folder with your pdf and ask, for example:

- "Make an explainer video of `paper.pdf`."
- "Is `paper.pdf` worth reading for my thesis? Make a short video."
- "Summarise lecture 4 (`Lecture4.pptx`), and then make a video of it."

You can also call the skill by name: `/study-explainer-video:study-explainer-video paper.pdf`. Claude first asks a few questions about you: what you already know, which
language you want and what the videos are for. It then reads the source, writes a script, checks the cut-outs and the layout, and builds the video in a folder
`explainer-video/` next to your file.

In the player, space plays and pauses, the arrow keys go one step back or forward (with shift: a chapter), `+` and `−` change the speed, `C` turns the subtitles on
or off and `F` is full screen.

**Without Claude**, you can write or edit the script yourself. It is a json file, described in
[script-format.md](skills/study-explainer-video/references/script-format.md). To build the example without a voice, from a clone of this repository:

```
python skills/study-explainer-video/scripts/setup_env.py
python skills/study-explainer-video/scripts/build.py examples/hash-tables/explainer-video/script_en.json --engine silent --open
```

This command replaces the example video by a silent one; `git checkout examples` brings it back. Use `python3` on Linux, and `python3.12` on macOS: the `python3` there is often an older one from Apple.

## Voices and privacy

| Engine | Voice | What leaves your computer | Languages |
|---|---|---|---|
| `edge` (default) | The read-aloud voices of Microsoft Edge, through [edge-tts](https://github.com/rany2/edge-tts) (LGPL 3.0) | **Every sentence the voice says goes to Microsoft** | About 75 languages; with buttons in English or Dutch |
| `kokoro` | [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0) | No text. The model comes from Hugging Face, which it may contact again to check for a newer one | English |
| `silent` | None; for a quick look at the layout | Nothing | All |

- **Claude reads your source.** Claude Code sends the text and page images of your paper or slides to Anthropic, or to the provider you configured, whichever voice
  you choose.
- **edge-tts is not a Microsoft product.** It uses the service behind the read-aloud button of Edge, without a key. I found no Microsoft terms that clearly
  allow or forbid this use, or that say whether you may publish the audio. For a video that you want to publish, use `kokoro` or a voice of which you know the
  terms. The example video uses `kokoro` for this reason.
- **The Edge service can change or stop.** It also slows down after a few requests, so the voice of a long video can take several minutes. The script tries again
  by itself and keeps what is finished.
- **Kokoro** needs Python 3.10 to 3.12 and about 2 GB of disk space, mostly for PyTorch. Ask Claude to "set up the local voice", or run `setup_env.py --kokoro`.
- **Watching sends nothing.** Audio, images and fonts are inside the HTML file, and the file blocks requests to other servers.

## Rights on papers and slides

You are responsible for having the right to use the papers and slides you give to this skill. A video contains images of the source, and its text is based on the
source. Watching such a video yourself is something else than sharing it: check the licence of the paper, or ask the author or lecturer, before you publish or
pass on a video. The source of the example was written for this repository.

## Settings

Two short Markdown files hold what Claude knows about the viewer. They stay outside the skill, so you can update or share it without your personal context.

| File | Content |
|---|---|
| `~/.study-explainer-video/profile.md` | You: study or job, what you know, languages, voice |
| `explainer-video-profile.md` in a folder of yours | One project or course: its goal, the context to connect to, what may not be said out loud |

Claude fills them in with you, from [these](skills/study-explainer-video/assets/profile-template.md) [templates](skills/study-explainer-video/assets/project-profile-template.md).
Two environment variables exist: `STUDY_EXPLAINER_VIDEO_HOME` moves the data folder, and `STUDY_EXPLAINER_VIDEO_PORT` changes the port of the library (8787).

## Video library

Ask Claude to "open my video library", or run `library.py --open` from the skill's `scripts` folder. It is a page on your own computer
(`http://127.0.0.1:8787`) with all the videos you built. You can search in what is said, continue where you stopped, and see chapters and transcript next to the
player. It is optional: every video also works on its own.

![The library: a video with its chapters and transcript, and other videos of the same topic (invented titles)](docs/library.png)

The library can also show a text to type along with a lecture, with its figures and your speed and progress ([typing.md](skills/study-explainer-video/references/typing.md)).

## Limits

- **Claude can be wrong.** It writes the explanation, and it can misread a table or simplify too much. The pages on screen are there for you to check. Read the
  source itself before you cite it.
- The result is an HTML player. There is no export to MP4, and the drawings are simple boxes and arrows.
- Slides become a pdf first, so animations and embedded videos are lost.
- For a scanned pdf without text, Claude has to work from the page images.
- The buttons of the player exist in English and Dutch. For another language you choose a voice yourself.
- A long paper costs a fair share of your Claude usage, because Claude reads the full text and looks at pages and screenshots.
- `library.py --autostart` works on Windows only.

### Tested

Version 0.1.0 was tested in December 2026:

- **Linux, Windows and macOS**, automatically on GitHub: the setup script, a build without a voice, a screenshot of the player and the pages of the library.
- **Linux by hand** (Debian 13): the plugin, the Edge and Kokoro voices, conversion of slides with LibreOffice, and the player and the library in Chrome. A fresh
  Claude Code session with only this plugin made a video of a small slide deck.
- **Not tested:** the voices on Windows and macOS, conversion with PowerPoint, and `--autostart`.

## Alternatives

- [NotebookLM](https://notebooklm.google.com) makes a video overview with less effort and no installation. You have less say in what is on screen.
- [Paper2Video](https://github.com/showlab/Paper2Video) makes a presentation video of a paper, with slides and a talking speaker.
- [paperview](https://github.com/ssrajadh/paperview) is a Claude Code plugin that makes an MP4 with a local voice.
- [ResearchStudio](https://github.com/microsoft/ResearchStudio) has a `paper2video` skill that makes a narrated MP4.
- [manoletre/explainer-video](https://github.com/manoletre/explainer-video) is a Claude Code skill that makes animated MP4 videos of papers.

Choose one of those if you want an MP4 to publish, or real animation. This skill fits better if you want to see the original tables and figures while they are
explained, and to study with pause questions.

## How it was built

I made this skill for my own studies, and wrote it with AI coding agents (mostly Claude Code). I decided what it should do and reviewed the results; the agents wrote
most of the code and text. This repository is a cleaned-up English version of my private one.

Bugs and ideas are welcome as issues: see [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

[MIT licence](LICENSE). Fonts and libraries by others are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
