# The demo video

`make demo-video` turns the narration script into a finished video of about four minutes,
in English and in French: a synthetic voice reads the script, the hub's own screens are
recorded automatically in time with the voice, and subtitles are made from the same text.
Everything runs on your machine. Nothing is sent to a cloud service, and there is no music.

Run it after `make demo-all`. It never runs in CI. A small smoke test (scene 1 only, no
voice) runs when you ask for it: `make demo-video-smoke`.

## What you get

All output goes to `demo-video-output/`. Git ignores this folder.

| File | What it is |
|---|---|
| `EGCS-GovHub-demo-EN.mp4` | English video, 1080p H.264, no subtitles drawn in |
| `EGCS-GovHub-demo-EN-subtitled.mp4` | the same video with the subtitles drawn in |
| `EGCS-GovHub-demo-EN.srt`, `.vtt` | the subtitles as separate files, for players and web pages |
| `EGCS-GovHub-demo-FR.mp4`, `-subtitled.mp4`, `.srt`, `.vtt` | the same four files in French |

At the end, the build prints each language's total length. The target is 3.5 to 4.5
minutes. The last full build ran 3:37 in English and 3:39 in French, using the title card
for scene 5 (see below).

The video is made of:

1. a title card: "Canadian AI Governance Hub: prototype demo, EGCS Group" and "All data
   shown is fictional";
2. the eight scenes, in order;
3. an end card with a contact placeholder (`[name] · [email] · [website]`). Fill this in
   in `end_card` in the script files.

The sound level of the whole video is normalised (EBU R128, -16 LUFS).

## What you need to install (once)

- **ffmpeg** (with libass for the subtitles; most packages include it):
  `sudo apt install ffmpeg` or `brew install ffmpeg`.
- **Piper**, the offline text-to-speech program:

  ```bash
  uv tool install --python 3.12 piper-tts
  ```

  This puts `piper` on your PATH. To use a copy somewhere else, set `PIPER=/path/to/piper`.

  Piper (piper-tts 1.9, from github.com/OHF-Voice/piper1-gpl) is GPL-3.0-or-later. It is
  only run as a separate program, the way ffmpeg is. It is not a dependency of the hub, is
  not in `uv.lock` and is not shipped with the hub. Its licence covers the program, not
  the audio it produces.
- **The voice models**: `make demo-video-voices`. This is the only step that goes online.
  It downloads two voices from a pinned revision of the rhasspy/piper-voices repository on
  Hugging Face into `demo-video-cache/voices/`, and checks each file against the SHA-256
  hashes in `data/demo-video/voices.toml`. If a file does not match, it is deleted.
- **The browser**: the Chromium that Playwright uses for `make demo-ui`.

## The voices and their licences

Each voice's licence comes from its training data, as stated in the voice's model card.
The voices repository itself is MIT-licensed. Both licences below allow commercial use.

| Language | Voice | Training data and licence | What you must do |
|---|---|---|---|
| English | `en_US-ljspeech-high` (US English, female) | LJ Speech dataset, public domain | nothing; a credit is courteous |
| French | `fr_FR-siwis-medium` (France French, female) | SIWIS French Speech Synthesis Database, CC BY 4.0. Fine-tuned from the Hi-Fi TTS reader 92 base model, also CC BY 4.0 | give credit (wording below) |

Notes on the choice:

- There is no Canadian-French Piper voice. The French voice is from France.
- These voices were rejected because their licences do not allow commercial use or add
  conditions: en_GB-alan (all rights reserved, not for commercial use), en_US-ryan
  (CC BY-NC-SA), en_US-lessac (Blizzard licence), fr_FR-tom (AGPLv3) and fr_FR-upmc
  (CC BY-SA).
- Acceptable alternatives, if you want a different sound: en_GB-cori-high (public domain),
  en_US-libritts_r-medium (CC BY 4.0), fr_FR-mls-medium (CC BY 4.0) and fr_FR-gilles-low
  (CC0, lower quality). To switch, add the voice to `voices.toml` with its hashes and
  change `voice =` in the script.

**Credit for the video description** (needed for the French voice):

> Synthetic narration made with Piper. English voice: en_US-ljspeech-high (LJ Speech
> dataset, public domain). French voice: fr_FR-siwis-medium (SIWIS French Speech Synthesis
> Database, CC BY 4.0; Hi-Fi TTS reader 92 base model, CC BY 4.0).

**Say that the voice is synthetic.** Put a line like this in the video's description
wherever you publish it:

> The narration is a synthetic (computer-generated) voice. / La narration est une voix
> de synthèse (générée par ordinateur).

## Making the video

```bash
make demo-all
```

```bash
make demo-video
```

`make demo-video` does the following, in order:

1. **Checks before it starts.** The hub must answer at http://127.0.0.1:8004, Piper and
   both voices must be installed, and the reviewer must have at least one open finding
   per language.
2. **Prepares the hub.** It adds the fictional DEMO systems to the hub's inventory as the
   live ServiceNow demo reads them. This uses an in-process mock; no real instance is
   contacted. With them, the fictional presenter (Pat Presenter) sees the nine affected
   DEMO systems in scene 4, ranked with DEMO-SYS-009 (no impact level) first and the
   retired one left out. The other fictional systems stay in the inventory.
3. **Makes the narration.** One audio file per scene, and measures how long each is.
4. **Records each scene in the hub.** The window is 1920x1080 at about 115% zoom. A
   yellow cursor moves slowly and shows a red ring on each click. The actions are paced
   to fit inside the scene's narration. If they finish early, the last frame is held.
   Off camera, the recorder signs in as the scene's fictional person.
5. **Puts it together.** Title card, scenes and end card are joined; the sound level is
   normalised; the subtitles are written and drawn into the second copy.

To build only one language, or only some scenes:

```bash
make demo-video LANG_ONLY=en
```

```bash
make demo-video SCENES=3,4
```

**Scene 6 uses up one finding each time.** The reviewer records a real decision in the
local hub, which is the point of the scene. The review queue starts with about fifteen open
findings. When none is left, the build stops before recording and says so. Start again
from a fresh hub with `make demo-all`.

**What the recorder can see.** The browser may only reach http://127.0.0.1:8004. Every
request to any other address is blocked, scripts can only open paths on the hub, and the
recording stops if the page ever leaves the hub. The hub runs in demo mode with fictional
people, so no password, token or key appears on screen.

## Scene 5: the real ServiceNow instance (you supply it)

Scene 5 shows the live ServiceNow demo (docs/demo-servicenow.md). The recorder cannot go
there: it only ever opens the local hub. You record it yourself and drop the file in:

- `demo-video-input/scene-5.mov` or `demo-video-input/scene-5.mp4`: a screen recording,
  any size. If it is longer than the narration, it is trimmed. If it is shorter, it is
  slowed down to fit. Its own sound is dropped.
- or `demo-video-input/scene-5.png`: a screenshot. The video pans slowly across it for
  the length of the narration.

If neither file is there, scene 5 is a plain title card ("Live ServiceNow tasks: see the
live demo") for the length of the narration.

Nothing is blurred automatically. **Before you add your clip, check that it shows no
secret**: no password, no instance name you would rather keep private, no personal email
address and no real records. Show only DEMO records.

How to record it: run `make demo-servicenow` and open the DEMO tasks list on your
instance. Record a slow scroll through the nine DEMO tasks: priority, group, English and
French text. Scene 5's narration (about 28 seconds) gives the length to aim for.

## Using your own voice for any scene

Put a recording at `demo-video-input/voice-<scene>.m4a` (`.wav` or `.mp3` also work), for
example `voice-3.m4a` for scene 3. It replaces the synthetic voice for that scene, in
every language you build. Build one language at a time if your recordings differ by
language. The video is paced to your recording's length. The subtitles still come from
the script text, so read the script as written.

## Changing the script and rebuilding

The script is data:

- `data/demo-video/script.en.toml`: English, final.
- `data/demo-video/script.fr.toml`: French, a **draft translation that is not verified**
  and needs a translator's review. While its `status` is not `final`, the French title
  card says "Traduction provisoire, non vérifiée".

Each `[[scene]]` has:

- `id` and `title`;
- `narration`: the text read aloud and used for the subtitles, word for word;
- `actions`: what happens on screen, for example `click`, `fill`, `highlight`, `scroll` or
  `pause`. The header of `script.en.toml` lists them all. Labels are the hub's own UI
  strings in that language;
- `setup`: actions done before the scene starts recording, off camera, such as signing in
  as the right fictional person.

After an edit, run `make demo-video` again. You can rebuild one scene with `SCENES=<n>`,
but the output then gets a `-scenes-<n>` suffix and is not the whole video.

Checks on the script, in `make test`:

- both files parse;
- every scene has narration, and every scene except 5 has actions;
- the French scenes match the English ones action for action;
- every label is a real UI string in that language;
- the subtitles fit two lines of 42 characters and follow the audio without overlapping;
- the URL guard refuses anything outside the hub;
- the French uses the terminology list's French for every term the English mentions. The
  same check also runs in `make terminology`.

Pacing settings live in `scripts/demo_video/record.py`: the zoom, the lead-in and hold
around each scene (`LEAD`, `TAIL`), and how long each kind of action takes. Voice speed
is set by `length_scale` in `voices.toml`; higher is slower.

## Smoke test

```bash
make demo-video-smoke
```

The smoke test records scene 1 in English, with silence in place of the voice. It needs
the hub running, but no voice model and no network. It checks that both videos, the
`.srt` and the `.vtt` were made, and that the video is 1080p H.264 with sound. Outside
this target it is skipped, so CI never runs it.
