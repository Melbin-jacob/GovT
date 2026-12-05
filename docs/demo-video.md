# The demo video

`make demo-video` turns the narration script into a narrated video of a little over
three minutes, in English and in French:

- a synthetic voice reads the script;
- the hub's own screens are recorded automatically, in time with the voice;
- subtitles are made from the same text.

Everything runs on your own machine. Nothing is sent to a cloud service, and there is no
music. The video is not padded to reach a length: each scene lasts as long as its
narration, plus a short pause.

Run it after `make demo-all`. It never runs in CI. A small smoke test (scene 1 only, with
silence instead of the voice) runs only when you ask for it: `make demo-video-smoke`.

## On a Mac (macOS, Apple silicon): the exact steps

Run every command from the repository folder, in Terminal.

**1. Install the tools (once).** You need Homebrew, Docker Desktop (for `make demo-all`)
and uv (`brew install uv`).

Install ffmpeg as Homebrew's `ffmpeg-full`, not the plain `ffmpeg` formula. The plain
formula no longer includes libass, so it cannot draw the subtitles and `make demo-video`
stops with "no 'subtitles' filter". `ffmpeg-full` is keg-only (Homebrew does not put it on
your PATH), so put it first on your PATH yourself:

```bash
brew install ffmpeg-full
```

```bash
echo 'export PATH="/opt/homebrew/opt/ffmpeg-full/bin:$PATH"' >> ~/.zshrc
```

Open a new Terminal window (or run `source ~/.zshrc`), then check that the right ffmpeg is
found first:

```bash
which ffmpeg ffprobe
```

Both lines must start with `/opt/homebrew/opt/ffmpeg-full/bin/`. If you installed the plain
`ffmpeg` formula earlier, it can stay installed; the PATH line puts `ffmpeg-full` before it.

Check that this ffmpeg can draw subtitles and encode H.264. Each command must print a
line:

```bash
ffmpeg -hide_banner -filters | grep -w subtitles
```

```bash
ffmpeg -hide_banner -encoders | grep -w libx264
```

`make demo-video` runs the same check and stops before recording if something is
missing. If the `subtitles` line is missing, the ffmpeg found first was built without
libass: usually the plain `ffmpeg` formula, because the PATH line above is missing or the
Terminal window is older than it.

You do not need a newer Python than the one macOS has. The `make` targets run Python
through uv, which brings Python 3.12. macOS's own `python3` (3.9) is only used for small
steps in `make demo-all` that work on it.

Install Piper as a separate tool (not part of the hub; see "Piper" below):

```bash
uv tool install --python 3.12 piper-tts==1.9.0
```

```bash
uv tool update-shell
```

Open a new Terminal window, then check it:

```bash
piper --version
```

This should print `piper 1.9.0`.

Install the hub's Python packages and the browser the recorder uses:

```bash
make setup
```

```bash
uv run playwright install chromium
```

**2. Download the voices (once).** This is the only step that goes online:

```bash
make demo-video-voices
```

**3. Start the hub with its demo data.** Start Docker Desktop first.

```bash
make demo-all
```

**4. Add your own scene 5** (see "Scene 5" below), for example:

```bash
mkdir -p demo-video-input
```

```bash
cp ~/Movies/servicenow-demo.mov demo-video-input/scene-5.mov
```

**5. Build both videos.** On a Mac, run the build under `caffeinate`, which keeps the Mac
awake (display, idle and system sleep) while the build runs:

```bash
caffeinate -dimsu make demo-video
```

It takes about 15 minutes. Do not use the Mac meanwhile, and leave the recording browser
window alone. If the Mac sleeps, or macOS slows the browser down (for example because its
window is hidden behind another app), a scene's actions fall behind its narration. The
build then stops (see "If a scene runs late" below).

The videos are written to `demo-video-output/`. A new build never overwrites a good one
with a bad one. Each language is written to a temporary folder first, and the previous
files are replaced only when the new video is complete and has passed the checks.

To build again later, re-run `make demo-all` first if the build says no open findings are
left (see "Scene 6" below).

**What was tested, and what was not.** These steps were run on Linux, not on a Mac:

- installing `piper-tts==1.9.0` with the command above;
- `make demo-video-voices`, with hashes checked;
- `make demo-video` against a running hub, giving both full videos.

For the Mac itself, it was checked that piper-tts 1.9.0 and all its dependencies
(onnxruntime among them) have ready-built wheels for macOS on Apple silicon. On their Mac,
the project owner found that Homebrew's plain `ffmpeg` formula has no `subtitles` filter
and that `ffmpeg-full` with the PATH line above works, hence step 1. On Linux it was
checked that the `make` targets and `make demo-all`'s closing summary work when the
`python3` found first is Python 3.9, as on macOS. Not tried on a Mac:

- the recording against the Docker Compose hub. In the test run, the hub's services ran
  without Docker and the access tokens came from a keys folder (`GOVHUB_KEYS_DIR`). On
  your Mac they come from the running control-centre container, as for
  `make demo-servicenow`.

The fonts differ on a Mac: cards and subtitles use Helvetica Neue or Arial where the
Linux build uses DejaVu Sans.

## What you get

All output goes to `demo-video-output/`, which git ignores.

| File | What it is |
|---|---|
| `EGCS-GovHub-demo-EN.mp4` | English video, 1080p H.264, no subtitles drawn in |
| `EGCS-GovHub-demo-EN-subtitled.mp4` | the same video, with the subtitles drawn in |
| `EGCS-GovHub-demo-EN.srt`, `.vtt` | the subtitles as separate files, for players and web pages |
| `EGCS-GovHub-demo-FR.mp4`, `-subtitled.mp4`, `.srt`, `.vtt` | the same four files in French |

At the end, the build prints each language's total length. The last full build, using the
title card for scene 5, gave 3:11 in English and 3:12 in French. That is
the natural length; nothing is added to stretch it. Your own scene-5 clip does not change
the length, because each scene is paced to its narration.

The video is, in order:

1. a title card: "Canadian AI Governance Hub: prototype demo, EGCS Group" and "All data
   shown is fictional" (5 seconds);
2. the eight scenes;
3. an end card (8 seconds) with:
   - a contact placeholder. Fill it in under `end_card` in the script files;
   - the voice credit (see "Voices and licences").

The sound level of the whole video is normalised (EBU R128, -16 LUFS).

## Piper: version and licence

The build uses **piper-tts 1.9.0** (from github.com/OHF-Voice/piper1-gpl). Its licence is
**GPL-3.0-or-later**, as its package metadata states.

Piper is an external tool, used the way ffmpeg is:

- it is not a dependency of the hub, not in `uv.lock`, and never shipped with the hub;
- `make demo-video` only runs the `piper` program. It finds it on your PATH, or at
  `PIPER=/path/to/piper`.

The GPL covers the program, not the audio it makes.

The older piper-tts 1.2.0 (MIT) is **not** used. Its phoneme component (piper-phonemize)
has no ready-built packages for macOS on Apple silicon, nor for Python 3.12 on Linux, so
it does not install on either machine.

At the start of each build, the build prints the Piper version it found, and warns if it
is not 1.9.

## Voices and licences

The voices come from the rhasspy/piper-voices repository on Hugging Face. That repository
states the MIT licence. The build pins one revision of it and checks every file against
the SHA-256 hashes in `data/demo-video/voices.toml`.

Each voice is also bound by the licence of the recordings it was trained on. These were
checked on the dataset owners' own pages on 2026-12-05.

| | English | French |
|---|---|---|
| Voice | `en_US-ljspeech-high`: **US English**, female | `fr_FR-siwis-medium`: **France French**, female |
| Trained on | the LJ Speech Dataset (keithito.com/LJ-Speech-Dataset): **public domain**. The page says "you may use it without attribution". | the SIWIS French Speech Synthesis Database (J. Yamagishi, P.-E. Honnet, P. N. Garner, A. Lazaridis; University of Edinburgh; doi:10.7488/ds/1705). Its README says it is "usable for any purpose, under the Creative Commons Attribution 4.0 International (CC BY 4.0) licence". |
| Base model | (trained from scratch) | fine-tuned from a model trained on the Hi-Fi Multi-Speaker English TTS Dataset (Bakhturina et al., 2021; openslr.org/109): **CC BY 4.0** |
| Commercial use | allowed | allowed, **with attribution** |
| Credit | not required. The English end card gives one anyway, as a courtesy. | **required**. The French end card gives it. |

**There is no Canadian-French voice in Piper**, so the French narration has a France
French accent. The English voice is American. Your own recording can replace the voice
of any scene, and your own clip can replace the picture of any scene (see "Using your own
recordings").

Voices rejected because their licences forbid commercial use or add conditions:

- en_GB-alan: all rights reserved, not for commercial use;
- en_US-ryan: CC BY-NC-SA;
- en_US-lessac: Blizzard licence;
- fr_FR-tom: AGPLv3;
- fr_FR-upmc: CC BY-SA.

### The credit

The end card of each video carries its own voice's credit (`credits` in the script files).

**English video:**

> Narration: synthetic voice, made with Piper (open source). Voice en_US-ljspeech-high,
> trained on the LJ Speech Dataset (Keith Ito and Linda Johnson, public domain).

**French video** (required wording, in French; the French is an unverified draft like the
rest of the French script):

> Narration : voix de synthèse, produite avec Piper (logiciel libre). Voix
> fr_FR-siwis-medium, entraînée sur la base SIWIS French Speech Synthesis Database
> (J. Yamagishi, P.-E. Honnet, P. N. Garner, A. Lazaridis, Université d'Édimbourg,
> doi:10.7488/ds/1705), CC BY 4.0, à partir d'un modèle entraîné sur le Hi-Fi
> Multi-Speaker English TTS Dataset (E. Bakhturina et coll., 2021), CC BY 4.0. Licence :
> creativecommons.org/licenses/by/4.0

If you replace every French scene's voice with your own recording, the SIWIS credit is
no longer needed. Remove it from `end_card` in `script.fr.toml`.

### Suggested lines for the video description

Say that the voice is synthetic, and repeat the credit where the video is published:

> The narration is a synthetic (computer-generated) voice made with Piper. English voice:
> en_US-ljspeech-high, trained on the LJ Speech Dataset (public domain). French voice:
> fr_FR-siwis-medium, trained on the SIWIS French Speech Synthesis Database (Yamagishi,
> Honnet, Garner, Lazaridis; University of Edinburgh; doi:10.7488/ds/1705), CC BY 4.0,
> fine-tuned from a model trained on the Hi-Fi Multi-Speaker English TTS Dataset
> (Bakhturina et al., 2021), CC BY 4.0 (creativecommons.org/licenses/by/4.0). All data
> shown is fictional.
>
> La narration est une voix de synthèse (générée par ordinateur) produite avec Piper.
> Toutes les données présentées sont fictives.

## What `make demo-video` does

1. **Checks before it starts.**
   - the hub answers at http://127.0.0.1:8004;
   - ffmpeg has what the build needs;
   - Piper and both voices are installed;
   - the reviewer has at least one open finding per language.
2. **Prepares the hub.** It adds the fictional DEMO systems to the hub's inventory, as the
   live ServiceNow demo reads them. They come from an in-process mock; no real instance
   is contacted. The other fictional systems stay.

   With the DEMO systems added, the fictional presenter (Pat Presenter) sees what scene
   4's narration describes:
   - the nine affected DEMO systems;
   - DEMO-SYS-009 (no impact level) ranked first;
   - the retired system left out.
3. **Makes the narration.** One audio file per scene, and it measures how long each is.
4. **Records each scene in the hub.**
   - The window is 1920x1080 at about 115% zoom.
   - A yellow cursor moves slowly and shows a red ring on each click.
   - The actions are paced to end with the scene's narration. If they finish early, the
     last frame is held. If they run up to 5 s late, the scene is lengthened by that much
     and the build says so. More than 5 s late, the build stops (see below).
   - Off camera, the recorder signs in as the scene's fictional person.
5. **Puts it together.** It joins the cards and scenes, normalises the sound, writes the
   subtitles, and draws them into the second copy. All of this goes to a temporary folder,
   `demo-video-output/.incomplete-<name>/`.
6. **Checks, then replaces.** All four files must be there, and both videos must have the
   length the scenes add up to (within 1 s). Only then do they replace the previous files
   of that name in `demo-video-output/`.

**If a scene runs late.** A scene whose actions ran more than 5 s past its narration
stops the build with a message such as:

```text
BUILD FAILED: [en] scene 8: the actions ran 81.0 s past the voice (the limit is 5 s). ...
The previous EN files in demo-video-output/ were not replaced.
```

The build never pads the video to cover a late scene. A delay that long almost always
means the computer slept or slowed the browser, not that the script is wrong. Rerun that
language, on a Mac under `caffeinate`:

```bash
caffeinate -dimsu make demo-video LANG_ONLY=en
```

To try only the late scene first, add `SCENES=8`. That writes a separate file named
`...-scenes-8`, which does not replace the full video. A language that had already
finished in the same run (English, if French failed) keeps its new, checked files.
A failed build may already have used up scene 6's open finding for that language. If the
rerun says no open findings are left, run `make demo-all` first.

To build only one language, or only some scenes:

```bash
make demo-video LANG_ONLY=en
```

```bash
make demo-video SCENES=3,4
```

**Scene 6 uses up one finding per language each time.** The reviewer records a real
decision in the local hub, which is the point of the scene. The queue starts with about
fifteen open findings. When none is left, the build stops before recording and says so.
To start again from a fresh hub, run `make demo-all`.

**What the recorder can see.**

- The browser may only reach http://127.0.0.1:8004. Every request to any other address
  is blocked.
- Scripts can only open paths on the hub.
- The recording stops if the page ever leaves the hub.

The hub runs in demo mode with fictional people, so no password, token or key appears on
screen.

## Scene 5: the real ServiceNow instance (you supply it)

Scene 5 shows the live ServiceNow demo (docs/demo-servicenow.md). The recorder only ever
opens the local hub, so you record this scene yourself:

- `demo-video-input/scene-5.mov` or `demo-video-input/scene-5.mp4`: a screen recording,
  any size. If it is longer than the narration it is trimmed; if shorter, it is slowed
  down to fit. Its own sound is dropped.
- or `demo-video-input/scene-5.png`: a screenshot. The video pans slowly across it for the
  length of the narration.

If neither file is there, scene 5 is a plain title card ("Live ServiceNow tasks: see the
live demo") for the length of the narration.

Nothing is blurred automatically. **Before you add your clip, check that it shows no
secret:** no password, no instance name you would rather keep private, no personal email
address and no real records. Show only DEMO records.

How to record it:

1. Run `make demo-servicenow`.
2. Open the DEMO tasks list on your instance.
3. Record a slow scroll through the nine DEMO tasks, showing priority, group, and the
   English and French text.

Scene 5's narration lasts about 25 seconds.

## Using your own recordings (any scene)

- **Your voice:** `demo-video-input/voice-<scene>.m4a` (`.wav` or `.mp3` also work), for
  example `voice-3.m4a` for scene 3. It replaces the synthetic voice for that scene, in
  every language you build, so build one language at a time if your recordings differ by
  language. The scene is paced to your recording's length. The subtitles still come from
  the script text, so read the script as written.
- **Your picture:** `demo-video-input/scene-<n>.mov`, `.mp4` or `.png` replaces the
  recording of scene `<n>`, handled the same way as scene 5.

## Changing the script and rebuilding

The script is data:

- `data/demo-video/script.en.toml`: English, final.
- `data/demo-video/script.fr.toml`: French. This is a **draft translation that is not
  verified** and needs a translator's review. While its `status` is not `final`, the
  French title card says "Traduction provisoire, non vérifiée".

Each `[[scene]]` has:

- `id` and `title`;
- `narration`: the text that is read aloud and used for the subtitles, word for word;
- `actions`: what happens on screen, such as `click`, `fill`, `highlight`, `scroll` or
  `pause`. The header of `script.en.toml` lists them all. Labels are the hub's own UI
  strings in that language.
- `setup`: what is done off camera before the scene, such as signing in as the right
  fictional person.

After an edit, run `make demo-video` again. With `SCENES=<n>` the output is named
`-scenes-<n>` and is not the whole video.

Checks on the script, run by `make test`:

- both files parse;
- every scene has narration, and every scene except 5 has actions;
- the French scenes match the English ones action for action;
- every label is a real UI string in that language;
- the end cards carry the voice credits;
- the subtitles fit two lines of 42 characters and follow the audio without overlapping;
- the URL guard refuses anything outside the hub;
- the French uses the terminology list's French for every term the English mentions
  (also in `make terminology`).

Pacing settings live in `scripts/demo_video/record.py`:

- zoom;
- the short pause before and after each scene (`LEAD`, `TAIL`);
- how long each kind of action takes.

Voice speed is `length_scale` in `voices.toml` (higher is slower; 1.0 is the voice's
natural pace).

## Smoke test

```bash
make demo-video-smoke
```

It records scene 1 in English with silence instead of the voice. It needs the hub
running, but no voice model and no network.

It checks that:

- both videos, the `.srt` and the `.vtt` were made;
- the video is 1080p H.264 with sound.

Outside this command the smoke test is skipped, so CI never runs it.
