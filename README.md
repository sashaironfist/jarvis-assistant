# Jarvis

A free, private voice assistant for Windows. Say **"Hey Jarvis"**, ask for something, and it answers out loud or does it on your PC.

Everything runs **on your own computer**: no accounts, no API keys, no subscriptions, and your voice never leaves your PC. (Only the weather tool goes online, to wttr.in.)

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
| "How's my battery?" / "Lock the PC" | System stuff |
| "Explain black holes in one sentence" | General questions and chat |

After it answers, you can ask a follow-up for a few seconds without saying "Hey Jarvis" again. Say "goodbye" or "never mind" to end early, and "start over" to make it forget the conversation.

## Requirements

- Windows 10 or 11
- [Python](https://www.python.org/downloads/) 3.10 to 3.13
- [Ollama](https://ollama.com) (free; runs the AI model)
- 8 GB of RAM at least (16 GB is better) and about 9 GB of disk space
- A microphone

No graphics card needed. On a laptop CPU (tested on a Ryzen 7 8845HS), replies take about 3 to 5 seconds.

## Setup

1. Download this project somewhere with a short path, like `Documents\Jarvis`. Either click the green **Code** button → **Download ZIP** and unzip it, or run:
   ```powershell
   git clone https://github.com/sashaironfist/jarvis-assistant.git "$HOME\Documents\Jarvis"
   ```
2. Install [Ollama](https://ollama.com) if you don't have it.
3. Double-click **`setup.bat`**. It installs the Python packages (about 200 MB), downloads the speech models (about 200 MB), and downloads the AI model if you don't have it (about 7 GB).
4. Double-click **`start.bat`** and say **"Hey Jarvis"**.

## Other ways to run it

```powershell
.\start.bat --text          # type instead of talking (great for testing)
.\start.bat --text --mute   # type, and don't speak the replies
.\start.bat --ptt           # press Enter to talk, no wake word
.\start.bat --say "Hello"   # test the voice
.\start.bat --list-devices  # list microphones
```

## Settings (`config.json`)

| Setting | What it does |
|---|---|
| `name` | What the assistant calls itself |
| `address_user_as` | How it addresses you now and then: `"sir"`, `"ma'am"`, your name, or `""` for nothing |
| `llm_model` | Any Ollama model that supports tools. `gemma4:e4b` is the default because it was the fastest *reliable* one in testing. `qwen3.5:4b` is smart but about 3 times slower on a CPU. Tiny models (`gemma4:e2b`, `qwen3.5:0.8b`) are quick but often *say* they did something without doing it |
| `wake_word` | `hey_jarvis`, another [openWakeWord](https://github.com/dscripka/openWakeWord) model (`alexa`, `hey_mycroft`), or a path to your own `.onnx` |
| `wake_threshold` | 0 to 1. Raise it if it wakes up by accident; lower it if it doesn't hear you |
| `whisper_model` | `tiny.en` (fastest), `base.en`, `small.en` (most accurate) |
| `input_device` | `null` for the Windows default mic, or part of a mic's name from `--list-devices` |
| `follow_up_seconds` | How long it keeps listening for a follow-up. `0` turns this off |
| `tts_engine` | `auto`, `piper` or `windows` |
| `piper_voice` | Any [Piper voice](https://rhasspy.github.io/piper-samples/), e.g. `en_GB-alan-medium`, `en_US-ryan-high`. Run setup again after changing it |
| `windows_voice` | Part of an installed Windows voice's name, used when Piper isn't available |
| `speech_rate` | -10 (slow) to 10 (fast) |
| `units` | `metric` or `imperial` |
| `home_city` | Your city for the weather. Empty means wttr.in guesses from your connection |
| `search_url` | Search engine, with `{}` where the query goes |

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

## Troubleshooting

- **"[!] The microphone is sending near-total silence".** Your mic is muted. Press the mic key on your keyboard, or go to Settings → System → Sound → Input and unmute it.
- **It doesn't wake up.** Run `start.bat --list-devices` and check it's using the right mic, then set `input_device`. Try a lower `wake_threshold` (e.g. 0.3), or use `--ptt`.
- **It wakes up by itself.** Raise `wake_threshold` (e.g. 0.7).
- **It cuts me off, or waits too long after I stop.** In a noisy room, use headphones or `--ptt`.
- **It hears itself talking.** Use headphones, or lower your speaker volume.
- **Setup says the path is too long, or "The filename or extension is too long".** Windows can't load some libraries from very deep folders. Move the Jarvis folder somewhere like `C:\Jarvis`, delete the `.venv` folder inside it, and run setup again.
- **Slow answers.** The very first answer after starting takes longer while the model loads (Jarvis does this in the background). After that, try `whisper_model: tiny.en`, or a smaller model (see `llm_model` above for the catch).

## Credits

Built on [openWakeWord](https://github.com/dscripka/openWakeWord), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com), [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0) and [wttr.in](https://wttr.in). Jarvis's own code is MIT-licensed (see `LICENSE`).
