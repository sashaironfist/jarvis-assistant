"""Start Jarvis.  python -m jarvis [--text] [--ptt] [--mute] [--say TEXT] [--list-devices] [--download-models]"""

import argparse
import re
import sys
import threading
import urllib.request

from . import __version__
from .config import MODELS_DIR, load_config

SLEEP_PHRASES = ("goodbye", "good bye", "go to sleep", "that's all", "that is all",
                 "never mind", "nevermind", "stop listening", "thanks that's it")
FORGET_PHRASES = ("forget everything", "new conversation", "start over", "clear your memory")


def matches(text, phrases):
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    return any(t == p or t.endswith(" " + p) or t.startswith(p + " ") for p in phrases)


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


# ------------------------------------------------------------------ main loops

def run_text(cfg, brain, mouth):
    print(f"Type to talk to {cfg['name']}. 'exit' to quit.\n")
    while True:
        try:
            text = input("You: ").strip()
        except EOFError:
            return
        if not text:
            continue
        if text.lower() in ("exit", "quit"):
            return
        if matches(text, FORGET_PHRASES):
            brain.reset()
            reply = "Done. Fresh start."
        else:
            reply = brain.ask(text)
        print(f"{cfg['name']}: {reply}\n")
        if mouth:
            mouth.say(reply)


def run_voice(cfg, brain, mouth, ears, push_to_talk):
    name = cfg["name"]
    wake_phrase = cfg["wake_word"].replace("_", " ") if not cfg["wake_word"].endswith(".onnx") else "the wake word"
    ears.start()
    mouth.say(f"{name} online.")
    while True:
        if push_to_talk:
            input("\nPress Enter, then speak...")
        else:
            print(f"\nListening for \"{wake_phrase}\"...  (Ctrl+C to quit)")
            ears.wait_for_wake_word()
        mouth.chime()
        ears.flush()

        wait = 5.0
        while True:  # keep the conversation going until it goes quiet
            audio = ears.record_command(wait_for_start=wait)
            if audio is None:
                break
            text = ears.transcribe(audio)
            if not text:
                break
            print(f"You: {text}")
            if matches(text, SLEEP_PHRASES):
                mouth.say("Very good.")
                break
            if matches(text, FORGET_PHRASES):
                brain.reset()
                reply = "Done. Fresh start."
            else:
                reply = brain.ask(text)
            print(f"{name}: {reply}")
            mouth.say(reply)
            ears.flush()
            wait = float(cfg["follow_up_seconds"])
            if push_to_talk or wait <= 0:
                break


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="jarvis", description="A free, private voice assistant for Windows.")
    parser.add_argument("--text", action="store_true", help="type instead of talking")
    parser.add_argument("--mute", action="store_true", help="with --text: don't speak the replies")
    parser.add_argument("--ptt", action="store_true", help="press Enter to talk instead of using the wake word")
    parser.add_argument("--say", metavar="TEXT", help="speak TEXT and exit (to test the voice)")
    parser.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    parser.add_argument("--download-models", action="store_true", help="download the speech models and exit")
    args = parser.parse_args()
    cfg = load_config()

    if args.list_devices:
        from .ears import list_input_devices
        list_input_devices()
        return
    if args.download_models:
        download_models(cfg)
        return

    print(f"{cfg['name']} v{__version__}")
    mouth = None
    if not (args.text and args.mute):
        from .mouth import Mouth
        mouth = Mouth(cfg)
        print(f"Voice: {mouth.voice.name}")
    if args.say:
        mouth.say(args.say)
        return

    from .brain import Brain
    from .tools import Toolbox
    announce = mouth.announce if mouth else (lambda text: print(f"\n{cfg['name']}: {text}"))
    brain = Brain(cfg, Toolbox(cfg, announce))
    brain.check()
    print(f"Brain: {cfg['llm_model']} (via Ollama)")
    threading.Thread(target=brain.warm_up, daemon=True).start()

    try:
        if args.text:
            run_text(cfg, brain, mouth)
            return
        from .ears import Ears
        ears = Ears(cfg, mouth)
        try:
            run_voice(cfg, brain, mouth, ears, args.ptt)
        finally:
            ears.stop()
    finally:
        brain.unload()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBye.")
