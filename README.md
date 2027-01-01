# memecut

Put moving memes into a video: the video freezes after your line, the meme plays with its own sound, then you go on.

![The editor with a licensed clip placed after a line](docs/screen.png)

It runs in your browser, on your own computer. Your video is never uploaded.

**Write the jokes** does the whole edit: open a talk, or only a voice recording, press one button, and an AI reads your words and plans real photos, big words, memes and sounds for each line. You get a normal timeline and change what you do not like.

```bash
python3 memecut.py talk.mp4
```

Needs Python 3.9 or newer and [ffmpeg](https://ffmpeg.org) with libass. No Python packages.

Run `ffmpeg -hide_banner -h filter=ass` to check whether your build supports captions.
If it reports `Unknown filter`, put a build with libass first on `PATH`.

## What it does

- Brings 12 clips of its own host, Tin Khoai the potato, free to use in paid videos.
- Searches a library of green screen memes and a library of meme sounds, and adds your own files. The green or blue background is removed for you, also from your own clips.
- Listens to your video with [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (optional), finds lines with a feeling and offers a meme for each. One button places them all.
- Freeze or overlay, big words, punch-in zoom, captions you can correct, background music that gets quieter under speech.
- Drag on the picture and on the timeline, undo, keyboard, 9:16, 16:9 and 1:1, English and Vietnamese.
- Exports an mp4 at a steady loudness, with a list of every meme used and its licence.

| Key | Does |
|---|---|
| Space | play or pause |
| Left, Right | small step |
| Delete | remove the chosen piece |
| Cmd or Ctrl + Z | undo |

`python3 memecut.py --project FOLDER --export` renders without opening the editor. A project is a folder with your video and a plain `project.json`, so a script or a coding agent can write it.

## Write the jokes

It uses your own [Claude Code](https://claude.com/claude-code) or Codex from the command line. Only the words of the video are sent. With any other AI: "Copy the task", then paste the answer back. `jokes.py` holds the rules the AI gets, so that is the file to change for your own sense of humour.

Photos come from Wikipedia and Wikimedia Commons with author and licence in the list next to your video. Look at every photo and meme before you post: the AI chooses by name and has not seen them.

## Listening

```bash
brew install whisper-cpp
export MEMECUT_WHISPER=/path/to/ggml-large-v3-turbo.bin
```

The suggestions come from a short list of words in English and Vietnamese. They find obvious lines and miss irony, so look at each one.

## Before you earn money from a video

A meme that everybody uses is not free to use. Famous clips and most meme sounds belong to somebody, and a platform may claim, mute or refuse to pay for the video. memecut shows what its library says about each clip and has a filter for the licensed ones. That label comes from the library: check the source yourself.

## Where files come from

Photos: [Wikimedia Commons](https://commons.wikimedia.org). Clips: [greenscreen.soupup.ai](https://greenscreen.soupup.ai). Sounds: [myinstants.com](https://www.myinstants.com). None of these sites is part of this project, and if one changes its pages, search stops until memecut is updated. The eight sound effects in `sounds/` are CC0, the font Anton is under the OFL.

## Tests

```bash
python3 test_memecut.py
```

MIT licence for the code.

### Optional local cue sheet (CLI)

For planned motion graphics, create a JSON file with the actual source duration in seconds and timestamp-ordered markers. For example, on a 33-second source:

```json
{"duration": 33, "markers": [{"at": 0, "label": "hook"}, {"at": 3.5, "label": "reveal", "transition": "cut"}, {"at": 32, "label": "outro"}]}
```

Import it with `python3 memecut.py --project FOLDER --import-cues cues.json` (an existing source video is required, or supply a local video as the positional argument). This saves the validated cue sheet in `project.json` without rendering, changing items, or making network requests. The optional `transition` is only a text note. Cues are source-timeline seconds in `[0, duration)`, with strictly increasing timestamps and distinct 30-fps source-relative render-frame positions. They are not automatically aligned to audio, shifted to output time, or applied as cuts. A different source duration requires editing/reimporting the sheet. The same optional metadata appears in the local export receipt. To remove cues, remove the `cues` field from the project JSON while the editor is closed. Timeline display and drag/delete UI remain future work (issue #1).
