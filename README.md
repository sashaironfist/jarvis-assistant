# Jarvis

A free, private voice assistant for Windows. Say **"Hey Jarvis"**, ask for something, and it answers out loud or does it on your PC: run system diagnostics, manage windows and apps, and build holographic 3D models you can spin around. It comes with a small desktop window: an animated orb, an optional chat, and settings.

Everything runs **on your own computer**: no accounts, no API keys, no subscriptions, and your voice never leaves your PC. (Only the weather tool goes online, to wttr.in, "look up …" asks Wikipedia, and the update check asks GitHub for the newest version number.)

```
 "Hey Jarvis"        speech → text          thinks + uses tools        text → speech
 openWakeWord  ──▶   faster-whisper   ──▶   local AI via Ollama   ──▶   Piper voice
```

## What it can do

| Say something like | What happens |
|---|---|
| "Open Spotify" / "Close Notepad" | Opens any app in your Start menu, or closes one (politely, so it can still ask to save) |
| "Search YouTube for lo-fi music" | Opens a web, YouTube, image or maps search |
| "Open github.com" | Opens a website |
| "What's the weather in London?" | Live weather |
| "Volume to 30" / "Mute" / "Next song" | Volume and media keys |
| "Set a 10 minute timer for pasta" | Speaks up when time's up |
| "Take a note: buy milk and eggs" / "What are my notes?" | Saves and reads notes (`notes.txt`) |
| "System status" / "What's using my CPU?" / "How much storage is left?" | CPU, memory, drives, battery and the busiest apps |
| "Light system diagnostics" / "Deep system diagnostics" / "Run SFC diag" | Checks and repairs Windows (see [System diagnostics](#system-diagnostics)) |
| "Network check" | Connection, latency and DNS, with a DNS flush if lookups fail |
| "Make a hologram of a jet engine" | Designs a 3D model and projects it (see [Holograms](#holograms)) |
| "Minimise everything" / "Snap this left" / "Take a screenshot" | Windows and the screen |
| "Find my resume and open it" / "Open Downloads" | Finds files in your usual folders |
| "Look up the Eiffel Tower" | A short summary from Wikipedia |
| "Clean up temp files" / "Update my apps" / "Empty the recycle bin" | Maintenance (asks first) |
| "Shut down" / "Restart the PC" / "Lock the PC" / "Cancel the shutdown" | Power (shutting down gives you 30 seconds to cancel) |
| "House party protocol" | Runs a protocol: several actions in a row (see [Protocols](#protocols)) |
| "Open a terminal in Downloads" / "Rename every photo in this folder by date" | A PowerShell window, or a command or whole script run for you (see [Terminal](#terminal)) |
| "Close yourself" / "Restart yourself" / "Mute your mic" | Jarvis itself |
| "Remember that I'm vegetarian" / "What do you know about me?" | Remembers facts about you between conversations (see [Smarts](#smarts)) |
| "What does this error mean?" / "What's on my screen?" | Knows which window you're in, and can look at your screen |
| Attach a PDF, photo, spreadsheet, recording... and ask about it | Reads almost any file (see [Attaching files](#attaching-files)) |
| "Explain black holes in one sentence" | General questions and chat |

Jarvis reads your tone, too: "oh brilliant, it's raining again" gets sympathy, not a cheerful weather report, and a sarcastic "sure, delete everything, why not" is never taken as an order.

After it answers, you can ask a follow-up for a few seconds without saying "Hey Jarvis" again. Say "goodbye" or "never mind" to end early, and "start over" to make it forget the conversation.

Some phrases work **instantly**, without waiting for the AI: "close yourself", "restart yourself", "light / deep system diagnostics", "run SFC (or DISM) diag", "check disk", "network check", "system status", "take a screenshot", "minimise everything", "lock the computer", "cancel the shutdown", "how are the diagnostics going", "… protocol", and "help" or "what can you do" (the full list). Anything else goes to the AI, which can do the same things however you phrase them.

### Asking first

Jarvis asks before anything risky: a **"Permission needed"** card shows what it wants to do, with **Yes, do it** and **No**. Answer with the buttons, by typing, or (when you asked by voice) just say yes or no. Only a clear yes counts: silence, "maybe" or "not sure" mean no.

Shutting down, restarting, deleting things and force-quitting **always** ask. Other commands ask too while "Ask before running commands" is on (Settings → Commands, on by default). Turn it off and harmless things just happen, but Windows commands that change anything still ask.

## Requirements

- Windows 10 or 11 (the window uses Microsoft Edge WebView2, which Windows 11 has built in and most Windows 10 PCs already have)
- [Python](https://www.python.org/downloads/) 3.10 to 3.13
- [Ollama](https://ollama.com) (free; runs the AI model)
- 8 GB of RAM at least (16 GB is better, and needed for the best holograms) and about 16 GB of disk space (9 GB without the hologram model)
- A microphone (without one, you can still type in the chat)

No graphics card needed. On a laptop CPU (tested on a Ryzen 7 8845HS), replies take about 3 to 5 seconds.

## Setup

### Quick install (one line)

Open **PowerShell** (Start menu → type *PowerShell*), paste this line and press Enter:

```powershell
irm https://raw.githubusercontent.com/sashaironfist/jarvis-assistant/main/install.ps1 | iex
```

It does everything below for you:

- Installs anything missing: **Git**, **Python 3.12** and **Ollama**. It asks first, and uses Windows' own app installer (winget), so they come from their official publishers.
- Downloads Jarvis into your user folder as **`Jarvis`** (for example `C:\Users\you\Jarvis`), with git so updates are one click.
- Runs the normal setup: Python packages, speech models, the AI models (it asks before the big hologram model), and a desktop shortcut if you want one.
- At the end, offers the optional [Hermes helper agent](#helper-agents-optional) (say no if unsure; you can add it later).

Then open Jarvis from the **J.A.R.V.I.S.** desktop shortcut, or `start.bat` in the Jarvis folder. Pasting the line again later updates Jarvis and fetches anything missing.

Want it in another folder? Run `$env:JARVIS_DIR = "D:\Jarvis"` first, then the install line.

### Install by hand

1. Download this project somewhere with a short path, like `C:\Jarvis`. Either click the green **Code** button → **Download ZIP** and unzip it, or run:
   ```powershell
   git clone https://github.com/sashaironfist/jarvis-assistant.git "$HOME\Jarvis"
   ```
2. Install [Ollama](https://ollama.com) if you don't have it.
3. Double-click **`setup.bat`**. It installs the Python packages (about 200 MB), downloads the speech models (about 200 MB), and downloads the AI models you don't have yet: the chat model (about 7 GB) and, if you say yes, the hologram model (about 6.6 GB). Run it again any time to fetch anything that's missing.
4. Double-click **`start.bat`** (or the **J.A.R.V.I.S.** shortcut setup offers to put on your desktop). The Jarvis window opens: say **"Hey Jarvis"**, or click the orb.

To make the desktop shortcut later, or give it your own icon (any picture; it's cut into a circle and kept only on your PC):

```powershell
.\start.bat --make-shortcut
.\start.bat --make-shortcut --icon "C:\path\to\picture.png"
```

## The window

- **The orb** shows what Jarvis is doing: blue when it's waiting, bright cyan while it listens (it pulses with your voice), amber while it thinks, rippling while it speaks. Click it to talk without the wake word.
- **Chat** (speech bubble, top right): type instead of talking, and see what Jarvis heard and which tools it used. Turn off "Speak replies to typed messages" for a silent chat.
- **Mic button**: mutes Jarvis's microphone (only Jarvis stops listening, nothing changes in Windows).
- **Hologram** (cube, top right): opens the projector, showing the last model Jarvis made.
- **Progress bars** appear under the header while diagnostics and scans run, and **permission cards** pop up when Jarvis needs a yes (the orb turns amber while it waits).
- **Settings** (gear): voice, speed, AI effect, microphone, wake word sensitivity, how long to wait when you pause, the speech model, hologram spin momentum, whether commands ask first, **Smarts** (answer effort, window awareness, what Jarvis remembers about you), **Updating Jarvis**, and everything in the next section.
- **Right-click** anywhere for a menu: copy, paste, copy a message, ask again, read it aloud, "ask about this" for selected text, and **Answer effort**: *quick* (short and fast), *normal*, or *thorough* (thinks first and gives more detail, a little slower). The menu also has talk now, the mic, the chat, a new conversation, the projector and settings.
- **Attach files** with the 📎 button, by dragging them onto the window, or by pasting (see [Attaching files](#attaching-files)).
- **Update notices**: when a newer Jarvis is on GitHub, a card says so each time you open the window (see [Updating Jarvis](#updating-jarvis)).

Your changes are saved to `profile/settings.json` and override `config.json`.

## Slash commands

In the chat, type `/` to see the commands, with suggestions as you type: **↑ ↓** to choose, **Tab** to complete, **Esc** to close. They run instantly, without the AI, and work in the terminal too (`--console` or `--text`; type `/help`).

| Command | What it does |
|---|---|
| `/help` | Everything Jarvis can do: these commands, the instant phrases, hologram controls, examples to ask, your protocols. Click a command in the list to use it. `/help model` explains one command; `/help diagnostics`, `/help holograms` and `/help protocols` explain a topic |
| `/new` | Start a fresh conversation (also `/clear`) |
| `/model [name]` | List your Ollama models, or switch (`/model qwen3`, any model that can use tools) |
| `/voice [name]` · `/speed [-10 to 10]` | List or switch voices, and how fast Jarvis talks |
| `/speech [model]` | List or switch the speech recognition model |
| `/status [cpu\|memory\|storage\|battery]` | System status |
| `/diag [light\|deep\|sfc\|dism\|disk\|network\|status]` | System diagnostics (`/diag` alone is the light one) |
| `/protocol [name]` | List your protocols, or run one |
| `/hologram [what]` · `/momentum [0 to 150]` | Open the projector or make a hologram, and how far a flick keeps it spinning |
| `/notes` · `/note <text>` | Read or save notes |
| `/mute` · `/unmute` | Jarvis's microphone |
| `/update [now]` | Check GitHub for a newer Jarvis; `/update now` installs it (see [Updating Jarvis](#updating-jarvis)) |
| `/memory [forget <words>\|forget all]` | What Jarvis remembers about you, or forget some (or all) of it |
| `/effort [quick\|normal\|thorough]` | How much thought goes into answers: quick and short, normal, or thorough (thinks first, more detail, a little slower). Also in the right-click menu |
| `/ps [command]` | Run a PowerShell command and see its output in the chat, or `/ps` alone to open a terminal window (also `/terminal`, `/cmd`) |
| `/speak [on\|off]` · `/confirm [on\|off]` | Speak typed replies; ask before running commands |
| `/settings` · `/shortcut` · `/version` | Open the settings, make a desktop shortcut, show what Jarvis is running on |
| `/restart` · `/quit` | Restart or close Jarvis |

A misspelt command gets a suggestion ("Did you mean /help?"), and settings you change this way are saved like the ones in the settings panel.

## System diagnostics

| Say | Runs |
|---|---|
| "Light system diagnostics" (or just "run diagnostics") | **SFC**: System File Checker checks Windows' own files and repairs damaged ones (about 10 to 20 minutes) |
| "Deep system diagnostics" | **DISM**, then **SFC**: DISM repairs the Windows image SFC repairs *from* (it can download clean files from Windows Update), then SFC checks every file (about 20 to 45 minutes) |
| "Run SFC diag" / "Run DISM diag" | Just that one |
| "Check disk" | **CHKDSK** scans drive C for file system errors while Windows keeps running (no restart, the drive stays usable) |
| "Network check" | Connection type, Wi-Fi signal, latency and DNS (no admin needed) |

These tools need administrator rights, so **Windows shows its usual admin prompt** and you approve it yourself (Jarvis never clicks it for you). A window opens showing the scan's progress, the progress bar in Jarvis follows along, and when it finishes Jarvis tells you what it found in plain English ("System File Checker found and repaired corrupt files…"). Ask "how are the diagnostics going?" any time. The full logs stay in `profile/diagnostics` (the last five runs).

## Holograms

Say **"make a hologram of a …"** (a sports car, a jet engine, a castle, a roller coaster with a loop-de-loop…). Jarvis's AI designs it out of simple 3D shapes, and the hologram window builds it piece by piece as the design streams in (about 1 to 4 minutes on a laptop CPU). A **fabrication log** in the corner shows how it's going: waking the designer, planning (you can read the plan as it's written), placing parts (the newest ones are listed), with a timer and a progress bar. Then:

- **Drag** to rotate it, **flick** it and it keeps spinning (how far: Settings → Holograms → *Spin momentum*), **right-drag** to pan, **scroll** to zoom. Point at a part to see its name.
- **Explode** pulls the parts apart. In exploded view, **click a part to focus on it**: the camera glides to it and the rest fades. Click empty space or press Esc to go back.
- Say "explode it", "put it back together", "stop spinning", "make it gold", "wireframe", "focus on the left wing", "zoom out", "reset the view" or "close the hologram", and these happen instantly.
- Ask for changes ("add a spoiler", "make the wheels bigger") and Jarvis redesigns it.
- **Save** it as `.glb` (opens in Windows' 3D Viewer, Blender, game engines) or `.stl` (for 3D printing), or **Open** / drag in your own `.glb`, `.gltf`, `.stl` or `.obj` file to project it.

The models are made by a small local AI, so think "detailed sketch", not CAD. To help it, the AI first writes a short plan (what makes the thing recognisable, and for a scene like a theme park, which landmarks to build). It then describes each part by what it's attached to and its real size ("the cab sits on top of the body, towards the front"), instead of guessing 3D coordinates. Jarvis works out the exact positions itself (`jarvis/assembly.py`), so parts don't float apart, pairs like wheels and wings come out as mirror images, and rows and rings of parts are evenly spaced.

## Protocols

A protocol is a list of actions that run together when you say "… protocol". These come built in:

| Protocol | Does |
|---|---|
| House party | Volume to 70%, opens Spotify |
| Clean slate | Minimises every window |
| Lockdown | Stops the music, minimises everything, locks the PC |
| Goodnight | Stops the music and puts the PC to sleep (asks first) |
| Focus | Minimises everything, stops the music, volume to 20%, and a 25-minute timer for a break |
| Good morning | The weather, how the PC is doing, and your latest notes |
| Health check | System status, what's using the CPU, and free disk space |
| Movie night | Minimises everything, volume to 60% |
| Silent running | Stops the music, volume to 0 |
| Back to work | Brings your windows back, volume to 40% |

Add your own under `"protocols"` in `config.json`. Each step is a tool with its settings, or something to say. Add `"report": true` to a step to have Jarvis say what it found (like the weather):

```json
"work mode": [
  {"tool": "open_app", "name": "Visual Studio Code"},
  {"tool": "volume", "action": "set", "level": 25},
  {"say": "Work mode engaged. Good luck."}
]
```

## Smarts

Jarvis's AI is small enough to run on a laptop, so it isn't a genius, but it tries to *understand* you rather than just match words:

- **It knows what you're doing.** With each question it's told the title of the window you're in, so "what does this mean?" or "summarise this page" make sense. (Settings → Smarts → *Notice which window I'm in*. Only the title is used, and it stays on your PC.)
- **It can look at your screen.** Ask "what's this error?" or "what am I looking at?" and it takes a screenshot, shows it to the AI (which can see pictures), and answers. The screenshot is never saved and never leaves your PC.
- **It remembers you.** Say "remember that my sister is called Mia" (saved instantly, word for word) or just mention "I'm vegetarian", and it knows from then on, in every conversation. See or remove what it knows in Settings → Smarts, or with `/memory`. Say "forget what you know about my job" to remove something. It's kept in `profile/memory.json`, which is never uploaded.
- **It thinks it through.** It works out what you actually mean, does every step of a multi-step request, asks one short question when a wrong guess would matter, and says when it isn't sure instead of making things up.
- **Thorough mode thinks first.** Set *Answer effort* to **thorough** (right-click, Settings, or `/effort thorough`) and Jarvis works the problem through before answering: about 20 seconds instead of 5, and much better at sums, plans and tricky questions. For the biggest brain, set `smart_model` to `"qwen3.5:9b"` (the hologram model) in `config.json`: smarter still, but about a minute per answer.

## Attaching files

Click the 📎 next to the message box, **drag files onto the window**, or **paste** (Ctrl+V) a copied file or screenshot. Then ask about them ("summarise this", "what's the total on this invoice?", "what's said in this recording?"), or just send them and Jarvis says what they are.

| Files | What Jarvis gets |
|---|---|
| Text, notes, code, JSON, logs, web pages, emails (`.eml`), notebooks | The text |
| Tables (CSV, TSV, Excel) | The rows, plus exact quick facts for each number column (highest, lowest, total, average), because small AIs are shaky at sums |
| Word, PowerPoint, OpenDocument, EPUB, RTF, PDF | The text (slides labelled) |
| Pictures (PNG, JPG, GIF, WebP, BMP, TIFF...) | The picture itself: the AI can see it |
| Audio (MP3, WAV, M4A, FLAC, OGG...) | What's said, written out by the speech recogniser (up to 30 minutes) |
| Video (MP4, MKV, MOV, AVI, WebM...) | Four frames to look at, plus what's said |
| Zip files | The list of what's inside |

It's built to stay quick on a laptop: a long file isn't stuffed whole into the AI. It gets the beginning, and it searches the rest when it needs to (so "is there an error anywhere in this log?" works on a big file). After the answer, the file shrinks to a short note in the conversation, so later questions stay fast, and the AI can still look things up in it. Files you drop or paste can be up to 50 MB; with the 📎 button, up to 2 GB. Everything stays on your PC.

PDFs: ordinary PDFs are read with a simple built-in reader. Scanned PDFs (pictures of pages) and some unusual ones come out empty; installing the free `pypdf` package (`.venv\Scripts\pip install pypdf`, about 300 KB) makes PDF reading much better, and Jarvis uses it automatically.

## Terminal

For jobs no other tool covers, Jarvis uses PowerShell:

- **Ask for it**: "how many files are in my Downloads?", "rename every photo in Pictures\Trip by the date it was taken". Jarvis writes the command (or a whole multi-line script), shows it to you on a permission card, and runs it once you say yes. It can run in a folder you name and take up to 10 minutes. The output appears in the chat like a terminal (click its header to fold it), and Jarvis tells you what it means.
- **Type it yourself**: `/ps Get-Printer` runs your own command and shows the output. Commands that change things still ask first.
- **Open a window**: "open a terminal in Documents", or `/ps` alone, opens a real PowerShell window you can type in, for long or interactive jobs. If Jarvis wants to start a command in it, it asks first.

## Helper agents (optional)

For long jobs that take many steps ("research the best budget laptops and write me a comparison", "go through the PDFs in Downloads\Invoices and total them by month"), Jarvis can hand the work to a helper agent and read you its answer:

1. **[Hermes Agent](https://hermesagent.com)** (free, by Nous Research) goes first. It runs on your PC with your local AI, so nothing leaves your computer.
2. If Hermes can't do it, Jarvis offers **[Claude Code](https://claude.com/claude-code)** instead. Claude is much more capable, but it runs online (the job is sent to Anthropic) and needs a Claude account, so Jarvis **always** asks first.

Jarvis asks before handing anything off, and a job can take several minutes (up to 15 for Hermes, 10 for Claude). Neither is needed for anything else Jarvis does.

**Setting up Hermes**: the [quick install](#quick-install-one-line) offers it at the end. Or, in the Jarvis folder, run:

```powershell
.\setup-hermes.ps1
```

It installs Hermes the light way (about 1 GB; its own Python and tools, kept apart from Jarvis; no web browser and no "control the mouse and keyboard" parts), makes a long-memory copy of the chat model (Hermes needs 64,000 tokens; nothing is downloaded), and points Hermes at your local Ollama, for pictures too. Run it again any time to repair the setup.

**What to expect on a laptop without a graphics card** (tested on a Ryzen 7, 32 GB): the first job after a while takes about 2 to 4 minutes before anything happens, later quick questions about 20 seconds, and a real job (like counting and comparing files) about 6 minutes. Small models sometimes get part of a job wrong while saying they finished; Jarvis can only switch to Claude when Hermes fails or says it couldn't, so check answers that matter. A bigger coding model (qwen3-coder) was tested too: no more accurate here, and 2.5 times slower.

Small models are slow and sometimes stumble at long jobs, which is when Claude helps. To use Claude, install [Claude Code](https://claude.com/claude-code) and sign in once. Turn either off in `config.json`: `helper_agent` (Hermes and Claude) and `claude_fallback` (only Claude).

## Updating Jarvis

Jarvis checks GitHub for a newer version each time you open it, and shows a card when there is one. Nothing about you is sent: it only downloads the version number and the date of the newest change.

- **If you used the quick install, or `git clone`**, click **Update now** on the card, or in Settings → *Updating Jarvis* → **Check for updates now**, or type `/update`. Jarvis downloads the new version with git. Then run **`setup.bat`** once (for any new packages or models) and restart Jarvis. You can also do it by hand:
  ```powershell
  git pull
  .\setup.bat
  ```
  Update now only works on the `main` branch, and won't overwrite Jarvis files you've changed yourself.
- **If you downloaded a ZIP**, click **Get it from GitHub**, download the new ZIP, and unzip it over your old Jarvis folder, replacing the files. Then run **`setup.bat`**.

Either way, **your `profile` folder is kept**: settings, voice training, your words and fixes, and what Jarvis remembers about you. To be extra safe before a big update, run `export-setup.bat` first (see below). Don't want the reminder? Click **Don't tell me again** on the card, or turn off *Tell me about updates* in Settings (`update_notice` in `config.json`).

## Move Jarvis to another PC

The code and AI models are the same on every PC (setup downloads them), but **your setup** (settings, voice training, your words and fixes, your icon) lives in the `profile` folder. To take it with you:

1. On this PC, double-click **`export-setup.bat`**. It makes `Jarvis-setup-<date>.zip` on your desktop (the diagnostics logs are left out). Copy it to the new PC (USB stick, OneDrive...).
2. On the new PC, open PowerShell and paste the [quick install](#quick-install-one-line) line. It installs Git, Python and Ollama if needed, Jarvis and its models, and (say yes at the end) the Hermes helper agent.
3. In the new Jarvis folder, bring your setup back:
   ```powershell
   cd "$HOME\Jarvis"
   .\start.bat --import-setup "C:\path\to\Jarvis-setup-<date>.zip"
   ```
   Any profile already there is kept as `profile-before-import-<date>`, not deleted.
4. Optional, for the Claude backup: install [Claude Code](https://claude.com/claude-code), run `claude` once and sign in.
5. Open Jarvis from the desktop shortcut.

The zip holds your voice profile, so keep it private. Mic tuning depends on the microphone, so run voice training again if the new PC's mic is different. If you downloaded extra voices (`--download-voices`), download them again on the new PC.

## Make it understand you

Speech recognition is trained mostly on "standard" accents, so it can struggle with an accent, a lisp, or apps with odd names. Jarvis can adapt to you, all on your PC:

- **Voice training** (Settings → *Train on my voice*, about 2 minutes). You say "Hey Jarvis" five times and read a few short phrases, plus "Open …" for apps you name. Jarvis then:
  - tunes the wake word to how *you* say it, and learns a personal voice check so it wakes for your "Hey Jarvis" and not for other speech;
  - tests each speech model on your recordings and picks the fastest one that understands you well (`small.en` usually wins for accents);
  - measures how loud you speak and how long you pause mid-sentence, so it doesn't cut you off;
  - finds words it consistently mishears and fixes them automatically.

  The recordings stay in memory during training and are then thrown away. Only the results are kept.
- **Your words**: names and apps you say often (qBittorrent, Discord, your friends' names). They're given to the speech model as hints, so it expects them and spells them your way.
- **Fixes**: "when you hear *cubic toilet*, I mean *qBittorrent*". The easiest way to add one: in the chat, click **Misheard?** under something you said and type what you actually said. Jarvis learns the fix (and any new words) and can redo the request.

All of this lives in the `profile` folder, which is never uploaded (it's in `.gitignore`). Delete the folder to start fresh.

## Voices

Pick a voice in Settings → Voice. The preview plays as you choose. Each voice can be sped up or slowed down, and the optional **AI effect** adds a subtle synthetic shimmer, for that computer-butler feel.

Setup downloads one British voice (Alan). For more refined British voices, including eight English men from the VCTK voice set and the Semaine voices, run this once (about 150 MB):

```powershell
.\start.bat --download-voices
```

Jarvis doesn't imitate any real actor's voice. Pick the British voice you like best.

## Other ways to run it

```powershell
.\start.bat --console          # in the terminal: talk, press Enter to talk now, or type a message
.\start.bat --text             # in the terminal, typing only (great for testing)
.\start.bat --text --mute      # type, and don't speak the replies
.\start.bat --say "Hello"      # test the voice
.\start.bat --list-devices     # list microphones
.\start.bat --download-voices  # extra British voices
.\start.bat --make-shortcut    # desktop shortcut (add --icon "picture.png" for your own icon)
.\start.bat --export-setup     # zip your settings and voice profile onto the desktop
.\start.bat --import-setup "Jarvis-setup.zip"   # bring them in on another PC
```

In the terminal, "close yourself" quits, and when Jarvis asks permission you type yes or no.

## Settings (`config.json`)

Most of these are also in the window's Settings, which is easier.

| Setting | What it does |
|---|---|
| `name` | What the assistant calls itself |
| `address_user_as` | How it addresses you now and then: `"sir"`, `"ma'am"`, your name, or `""` for nothing |
| `llm_model` | Any Ollama model that supports tools. `gemma4:e4b` is the default because it was the fastest *reliable* one in testing. `qwen3.5:4b` is smart but about 3 times slower on a CPU. Tiny models (`gemma4:e2b`, `qwen3.5:0.8b`) are quick but often *say* they did something without doing it |
| `hologram_model` | The model that designs holograms. `qwen3.5:9b` by default: it plans 3D layouts much better than the chat model, and it only loads while a hologram is being made. Install it with `ollama pull qwen3.5:9b` (6.6 GB). Leave it empty, or skip installing it, to use `llm_model` instead |
| `wake_word` | `hey_jarvis`, another [openWakeWord](https://github.com/dscripka/openWakeWord) model (`alexa`, `hey_mycroft`), or a path to your own `.onnx` |
| `wake_threshold` | 0 to 1. Raise it if it wakes up by accident; lower it if it doesn't hear you. Voice training sets this for you |
| `whisper_model` | `tiny.en` (fastest), `base.en`, `small.en` (most accurate, best for accents) |
| `input_device` | `null` for the Windows default mic, or part of a mic's name from `--list-devices` |
| `follow_up_seconds` | How long it keeps listening for a follow-up. `0` turns this off |
| `pause_seconds` | How long you can pause before Jarvis decides you've finished. Raise it if it cuts you off |
| `speech_threshold` | How loud counts as speech (mic level). Voice training sets this for you |
| `tts_engine` | `auto`, `piper` or `windows` |
| `piper_voice` | Any [Piper voice](https://rhasspy.github.io/piper-samples/), e.g. `en_GB-alan-medium`, `en_GB-vctk-medium`. Run setup again after changing it |
| `piper_speaker` | For voices with several speakers, which one (e.g. `p232` for `en_GB-vctk-medium`) |
| `windows_voice` | Part of an installed Windows voice's name, used when Piper isn't available |
| `speech_rate` | -10 (slow) to 10 (fast) |
| `voice_effect` | `none`, or `ai` for the synthetic shimmer |
| `speak_typed_replies` | Whether replies to typed chat messages are spoken too |
| `units` | `metric` or `imperial` |
| `home_city` | Your city for the weather. Empty means wttr.in guesses from your connection |
| `search_url` | Search engine, with `{}` where the query goes |
| `confirm_commands` | `true` (default): ask before running commands. Risky ones (shutting down, deleting, force-quitting) always ask |
| `helper_agent` | `true` (default): hand long, many-step jobs to Hermes Agent if it's installed (see [Helper agents](#helper-agents-optional)). Always asks first |
| `hermes_model` | The model Hermes uses, e.g. `gemma4-e4b-64k`. Empty (default): Hermes's own setting |
| `claude_fallback` | `true` (default): if Hermes can't do a job, offer Claude Code. It runs online, so it always asks first |
| `hologram_momentum` | How far a flicked hologram keeps spinning: `0` stops when you let go, `0.7` is the default, `1` coasts longest (Settings goes up to 1.5) |
| `effort` | How much thought goes into answers: `quick`, `normal` (default) or `thorough`. Also in the right-click menu |
| `update_notice` | `true` (default): say so when a newer Jarvis is on GitHub, each time the window opens (see [Updating Jarvis](#updating-jarvis)) |
| `smart_model` | A bigger model to use while effort is `thorough`, e.g. `qwen3.5:9b` (smarter, about a minute per answer). Empty (default) means `llm_model`, thinking first |
| `notice_active_window` | `true` (default): tell the AI the title of the window you're in, so "this" makes sense |
| `protocols` | Your protocols (see [Protocols](#protocols)) |

## Add your own abilities

Open `jarvis/tools.py` and add a method to `Toolbox`:

```python
@tool("Tell the user a random number.",
      top=("integer", "The biggest number allowed"))
def random_number(self, top):
    import random
    return str(random.randint(1, int(top)))
```

That's all. The AI sees the description and calls the method when it fits. Return a short string, and Jarvis turns it into a spoken reply.

For a simple action whose result can be spoken as-is ("Opening Spotify."), add `final=True` to `@tool(...)`. Jarvis then speaks the result directly instead of asking the AI to phrase it, which saves a few seconds. If the action fails, return a string starting with `Error` so the AI explains the problem.

The window is a single web page, `jarvis/ui/index.html`, talking to `jarvis/gui.py`. Open it in a normal browser to see a demo version. The hologram projector is `jarvis/ui/holo.html` (three.js), driven by `jarvis/hologram.py`. Instant phrases live in `jarvis/commands.py`. Slash commands live in `jarvis/slash.py`: add a method marked `@command(...)` and it shows up in `/help` and the chat's suggestions.

## Tests

```powershell
.\.venv\Scripts\python -m unittest
```

They take about a second, and don't need Ollama, a microphone or speakers. They never run anything on your PC or touch your `profile/`, because the AI, the tools and the window are replaced with stand-ins. They check:

- the instant phrases, and that ordinary requests still go to the AI;
- slash commands;
- that only a clear yes counts, and that shutting down or deleting always asks first;
- holograms, and the repairs that keep parts attached;
- voice fixes;
- settings, the update check, moving your setup to another PC, and the terminal tools (all faked: nothing runs or goes online);
- that the window's pages parse (needs [Node.js](https://nodejs.org); skipped without it).

GitHub runs them on every pull request and every push to `main`.

## Troubleshooting

- **Nothing happens when I double-click `start.bat`.** Look in `jarvis.log` in the Jarvis folder for the error. Or run `start.bat --console` to see it in a terminal.
- **It mishears me.** Run voice training (Settings → *Train on my voice*), then use **Misheard?** in the chat for anything it still gets wrong. Switching to `small.en` in Settings helps a lot with accents.
- **"The microphone is sending near-total silence".** Your mic is muted. Press the mic key on your keyboard, or go to Windows Settings → System → Sound → Input and unmute it.
- **It doesn't wake up.** Check it's using the right mic (Settings → Microphone), raise the wake word sensitivity, or run voice training. You can always click the orb instead.
- **It wakes up by itself.** Lower the wake word sensitivity.
- **It cuts me off, or waits too long after I stop.** Change "Pause before I reply" in Settings. In a noisy room, use headphones.
- **It hears itself talking.** Use headphones, or lower your speaker volume.
- **Setup says the path is too long, or "The filename or extension is too long".** Windows can't load some libraries from very deep folders. Move the Jarvis folder somewhere like `C:\Jarvis`, delete the `.venv` folder inside it, and run setup again.
- **Diagnostics say the admin prompt was declined.** SFC, DISM and CHKDSK need administrator rights: say the command again and click **Yes** on Windows' prompt. On a standard (non-admin) account, someone with an admin password has to approve it.
- **The hologram looks odd or simple.** It's designed by the local AI from basic shapes. Ask for changes ("make the wings longer"), or try again for a different design. Make sure `qwen3.5:9b` is installed (see `hologram_model`); without it, the smaller chat model designs them.
- **Slow answers.** The very first answer after starting takes longer while the model loads (Jarvis does this in the background). After that, try the `base.en` or `tiny.en` speech model, or a smaller AI model (see `llm_model` above for the catch).

## Credits

Built on [openWakeWord](https://github.com/dscripka/openWakeWord), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com), [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0), [pywebview](https://pywebview.flowrl.com), [three.js](https://threejs.org) (MIT, in `jarvis/ui/vendor/three`), [wttr.in](https://wttr.in) and [Wikipedia](https://www.wikipedia.org). Voices: Piper's `en_GB` models; the multi-speaker one is trained on the [VCTK](https://datashare.ed.ac.uk/handle/10283/3443) corpus. Jarvis's own code is MIT-licensed (see `LICENSE`).
