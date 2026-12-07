"""Start Jarvis.

    python -m jarvis                 the GUI (default)
    python -m jarvis --console       in the terminal: talk, press Enter to talk now, or type
    python -m jarvis --text          in the terminal, typing only (no microphone)
    python -m jarvis --say "Hello"   test the voice
    python -m jarvis --list-devices  list microphones
    python -m jarvis --download-models
    python -m jarvis --download-voices extra British voices to choose from in Settings
    python -m jarvis --make-shortcut [--icon picture.png]   a desktop shortcut (optionally with your own icon)
    python -m jarvis --export-setup [FOLDER]   zip your settings and voice training (to the Desktop)
    python -m jarvis --import-setup ZIP        restore them on another PC (then run setup again)
"""

import argparse
import os
import sys
import threading
import urllib.request

from . import __version__
from .config import MODELS_DIR, load_config


# ------------------------------------------------------------------ model downloads

def download_piper_voice(name):
    lang_region, speaker, quality = name.split("-", 2)
    lang = lang_region.split("_")[0]
    base = (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
            f"{lang}/{lang_region}/{speaker}/{quality}/{name}")
    dest = MODELS_DIR / "piper"
    dest.mkdir(parents=True, exist_ok=True)
    for ext in (".onnx.json", ".onnx"):
        target = dest / (name + ext)
        if target.exists():
            continue
        partial = target.with_suffix(target.suffix + ".part")
        urllib.request.urlretrieve(base + ext, partial)
        partial.replace(target)


def download_models(cfg):
    print("1/3  Wake word model (openWakeWord)...")
    import openwakeword.utils
    openwakeword.utils.download_models(model_names=[cfg["wake_word"]])

    print(f"2/3  Speech recognition model (Whisper {cfg['whisper_model']})...")
    from faster_whisper import download_model
    download_model(cfg["whisper_model"], output_dir=str(MODELS_DIR / "whisper" / cfg["whisper_model"]))

    print(f"3/3  Voice (Piper {cfg['piper_voice']})...")
    try:
        download_piper_voice(cfg["piper_voice"])
    except Exception as e:
        print(f"     Couldn't download the Piper voice ({e}); Jarvis will use a Windows voice.")
    print("Models ready.")


EXTRA_VOICES = ("en_GB-semaine-medium", "en_GB-vctk-medium")


def download_extra_voices():
    for i, name in enumerate(EXTRA_VOICES, 1):
        print(f"{i}/{len(EXTRA_VOICES)}  Piper voice {name} (about 77 MB)...")
        download_piper_voice(name)
    print("Done. Pick a voice in Settings, Voice.")


# ------------------------------------------------------------------ console mode

def run_console(cfg, text_only, mute):
    from .assistant import Assistant
    from .brain import BrainUnavailable
    name = cfg["name"]

    def on_event(kind, data):
        if kind == "message":
            if data["role"] == "user" and data["source"] == "voice":
                heard = data.get("heard")
                extra = f"   (heard \"{heard}\", fixed by your profile)" if heard and heard != data["text"] else ""
                print(f"You: {data['text']}{extra}")
            elif data["role"] == "assistant" and data["source"] != "timer":
                print(f"{name}: {data['text']}\n")
        elif kind == "state" and data["state"] == "idle" and not text_only:
            print(f"\nListening for \"hey {name.lower()}\"...  (Enter = talk now, or type a message; Ctrl+C quits)")
        elif kind == "confirm":
            detail = f"\n    {data['detail']}" if data.get("detail") else ""
            print(f"\n{name}: {data['question']}{detail}\n  Type yes or no{' (or say it)' if data.get('voice') else ''}.")
        elif kind == "confirm_done":
            print("  Going ahead." if data["answer"] else "  Not done.")
        elif kind == "task":
            step = 100 if data.get("done") else int((data.get("percent") or 0) // 10 * 10)
            if progress.get(data["id"]) != step:  # every 10%, not every update
                progress[data["id"]] = step
                print(f"  [{data['label']}: {'done' if data.get('done') else str(step) + '%'}]")

    progress = {}

    try:
        assistant = Assistant(cfg, on_event=on_event, voice=not text_only, speak=not mute)
    except BrainUnavailable as e:
        sys.exit(str(e))
    def quit_now(restart):  # "close yourself"
        assistant.shutdown()
        os._exit(0)
    assistant.on_exit = quit_now
    print(f"Brain: {cfg['llm_model']} (via Ollama)")
    if assistant.mouth:
        print(f"Voice: {assistant.mouth.voice.name}")

    try:
        if not text_only:
            threading.Thread(target=assistant.run_voice, daemon=True).start()
        else:
            print(f"Type to talk to {name}. 'exit' to quit.\n")
        while True:
            try:
                text = input("" if not text_only else "You: ").replace("﻿", "").strip()  # piped input may start with a BOM
            except EOFError:
                return
            if text.lower() in ("exit", "quit"):
                return
            if text and assistant.pending_confirm:  # the answer to "shall I...?"
                assistant.answer_confirm_text(text)
            elif text:
                # in a thread, so this loop can still read a yes/no if the command asks for one
                turn = threading.Thread(target=assistant.handle, args=(text, "typed"), daemon=True)
                turn.start()
                while turn.is_alive():
                    turn.join(0.1)
                    if assistant.pending_confirm:
                        try:
                            answer = input("yes/no: ").replace("﻿", "").strip()
                        except EOFError:
                            answer = "no"
                        assistant.answer_confirm_text(answer)
            elif not text_only:
                assistant.listen_now()
    finally:
        assistant.shutdown()


def main():
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="jarvis", description="A free, private voice assistant for Windows.")
    parser.add_argument("--console", action="store_true", help="run in the terminal instead of the GUI")
    parser.add_argument("--text", action="store_true", help="terminal, typing only (no microphone)")
    parser.add_argument("--mute", action="store_true", help="with --text or --console: don't speak replies")
    parser.add_argument("--say", metavar="TEXT", help="speak TEXT and exit (to test the voice)")
    parser.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    parser.add_argument("--download-models", action="store_true", help="download the speech models and exit")
    parser.add_argument("--download-voices", action="store_true", help="download extra British voices and exit")
    parser.add_argument("--make-shortcut", action="store_true", help="put a shortcut to the Jarvis window on the desktop")
    parser.add_argument("--icon", metavar="PICTURE", help="with --make-shortcut: make the icon from this picture")
    parser.add_argument("--export-setup", nargs="?", const="", metavar="FOLDER",
                        help="zip your settings, voice training and icon (to the Desktop unless FOLDER is given)")
    parser.add_argument("--import-setup", metavar="ZIP", help="restore an --export-setup zip on this PC")
    args = parser.parse_args()
    cfg = load_config()

    if args.export_setup is not None:
        from .backup import export_setup
        path = export_setup(args.export_setup or None)
        print(f"Exported to {path}")
        print("On the other PC: run setup, then start.bat --import-setup with this file, then setup once more.")
        print("It holds your voice training, so keep it private.")
    elif args.import_setup:
        from .backup import import_setup
        count, kept = import_setup(args.import_setup)
        print(f"Restored {count} files into the profile folder.")
        if kept:
            print(f"Your previous profile is kept in {kept}.")
        print("Now run setup.bat once more: it downloads the AI models and voice your settings use.")
    elif args.list_devices:
        from .ears import list_input_devices
        list_input_devices()
    elif args.download_models:
        download_models(cfg)
    elif args.download_voices:
        download_extra_voices()
    elif args.make_shortcut:
        from .shortcut import CUSTOM_ICON, create_shortcut, make_icon
        if args.icon:
            make_icon(CUSTOM_ICON, source=args.icon)
            print(f"Icon made from {args.icon}.")
        print(f"Shortcut created: {create_shortcut(cfg)}")
    elif args.say:
        from .mouth import Mouth
        Mouth(cfg).say(args.say)
    elif args.console or args.text:
        print(f"{cfg['name']} v{__version__}")
        run_console(cfg, text_only=args.text, mute=args.mute)
    else:
        from .gui import run_gui
        run_gui(cfg)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBye.")
