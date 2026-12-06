# Jarvis

A free, private voice assistant for Windows. Say **"Hey Jarvis"**, ask for something, and it answers out loud or does it on your PC: run system diagnostics, manage windows and apps, and build holographic 3D models you can spin around. It comes with a small desktop window: an animated orb, an optional chat, and settings.

Everything runs **on your own computer**: no accounts, no API keys, no subscriptions, and your voice never leaves your PC. (Only the weather tool goes online, to wttr.in, and "look up …" asks Wikipedia.)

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
| "Remember that my locker code is 4512" / "What are my notes?" | Saves and reads notes (`notes.txt`) |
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
| "Close yourself" / "Restart yourself" / "Mute your mic" | Jarvis itself |
| "Explain black holes in one sentence" | General questions and chat |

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

1. Download this project somewhere with a short path, like `Documents\Jarvis`. Either click the green **Code** button → **Download ZIP** and unzip it, or run:
   ```powershell
   git clone https://github.com/sashaironfist/jarvis-assistant.git "$HOME\Documents\Jarvis"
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
- **Settings** (gear): voice, speed, AI effect, microphone, wake word sensitivity, how long to wait when you pause, the speech model, hologram spin momentum, whether commands ask first, and everything in the next section.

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

Say **"make a hologram of a …"** (a sports car, a jet engine, a castle, a robot arm…). Jarvis's AI designs it out of simple 3D shapes, and the hologram window builds it piece by piece as the design streams in (about 30 to 60 seconds on a laptop CPU). Then:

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

Add your own under `"protocols"` in `config.json`. Each step is a tool with its settings, or something to say:

```json
"work mode": [
  {"tool": "open_app", "name": "Visual Studio Code"},
  {"tool": "volume", "action": "set", "level": 25},
  {"say": "Work mode engaged. Good luck."}
]
```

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
| `hologram_momentum` | How far a flicked hologram keeps spinning: `0` stops when you let go, `0.7` is the default, `1` coasts longest (Settings goes up to 1.5) |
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
- holograms;
- voice fixes;
- settings;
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
