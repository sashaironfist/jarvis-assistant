"""The desktop window: an animated orb, an optional chat panel, settings and voice training.

The interface itself is a web page (ui/index.html) shown with pywebview, which uses the
Edge WebView2 that comes with Windows. The page calls the Bridge methods below, and
Python pushes live events back to it (state changes, mic level, messages).

Holograms open in a second window (ui/holo.html). Its 3D engine (three.js) is made of
JavaScript modules, which browsers only load over http, so a tiny file server on this
computer (127.0.0.1 only) serves the ui folder to it.
"""

import base64
import datetime
import functools
import http.server
import json
import re
import subprocess
import tempfile
import sys
import threading
import traceback
from pathlib import Path

from . import __version__
from .config import ROOT

UI_DIR = Path(__file__).parent / "ui"
UI_PATH = UI_DIR / "index.html"
LOG_PATH = ROOT / "jarvis.log"
SETTING_KEYS = ("name", "speech_rate", "voice_effect", "wake_threshold", "pause_seconds", "whisper_model",
                "follow_up_seconds", "speak_typed_replies", "input_device", "llm_model", "confirm_commands",
                "hologram_momentum", "update_notice", "effort", "notice_active_window")
MAX_OPEN_BYTES = 200 * 1024 * 1024
MAX_ATTACH_BYTES = 50 * 1024 * 1024     # dropped or pasted files come through the page, so keep them smaller
MAX_READ_BYTES = 2 * 1024 * 1024 * 1024  # files picked with the attach button
MAX_ATTACH_FILES = 10


class Bridge:
    """Everything the page can call as window.pywebview.api.<method>(...).
    (pywebview only exposes names without a leading underscore.)"""

    def __init__(self, gui):
        self._gui = gui

    @property
    def _a(self):
        if not self._gui.assistant:
            raise RuntimeError("Jarvis is still starting up.")
        return self._gui.assistant

    # ---- startup

    def get_init(self):
        return self._gui.snapshot()

    # ---- talking

    def send(self, text, files=None):
        a = self._a
        if a.pending_confirm and not files:  # typed while I'm asking "shall I...?": that's the answer
            a.answer_confirm_text(text)
            return
        threading.Thread(target=a.handle, args=(text, "typed", None, list(files or [])), daemon=True).start()

    # ---- attaching files (button, drag and drop, paste)

    def pick_files(self):
        """The attach button: Windows' own Open dialog. Returns what each file turned out to be."""
        import webview
        paths = self._gui.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True)
        return [self._attach(Path(p)) for p in (paths or [])[:MAX_ATTACH_FILES]]

    def attach_path(self, path):
        """A file dropped on the window, when the window can tell where it is on disk."""
        path = Path(str(path))
        return self._attach(path) if path.is_file() else {"error": "I couldn't find that file."}

    def attach_data(self, name, data):
        """A file dropped or pasted that only came with its contents (base64)."""
        raw = base64.b64decode(data or "")
        if len(raw) > MAX_ATTACH_BYTES:
            return {"name": name, "error": "That's too big to send this way (over 50 MB). Use the attach button."}
        folder = Path(tempfile.gettempdir()) / "jarvis-uploads"
        folder.mkdir(exist_ok=True)
        safe = re.sub(r'[\\/:*?"<>|]+', "_", Path(str(name)).name).strip() or "pasted"
        path = folder / safe
        path.write_bytes(raw)
        return self._attach(path)

    def _attach(self, path):
        if path.stat().st_size > MAX_READ_BYTES:
            return {"name": path.name, "error": "That file is over 2 GB, too big for me to read."}
        try:
            return self._a.attach(path)
        except Exception as e:
            self._gui.log(f"  [file] {path.name}: {e}")
            return {"name": path.name, "error": f"I couldn't read it: {e}"}

    def listen_now(self):
        self._a.listen_now()

    def set_mic(self, on):
        self._a.set_mic(bool(on))

    def stop_speaking(self):
        if self._a.mouth:
            self._a.mouth.stop()

    def new_conversation(self):
        self._a.brain.reset()

    def answer_confirm(self, cid, yes):
        """The Yes / No buttons on a 'Shall I...?' card."""
        return self._a.answer_confirm(cid, bool(yes))

    def open_hologram(self):
        self._gui.open_hologram()

    # ---- updates

    def check_updates(self):
        from .updates import check
        return check() or {"error": "Couldn't reach GitHub to check. Are you online?"}

    def install_update(self):
        from .updates import install
        ok, text = install()
        return {"ok": ok, "text": text}

    def updates_off(self):
        self._a.apply_settings({"update_notice": False})
        return self._gui.snapshot()

    def open_page(self, url):
        import webbrowser
        if str(url).startswith("https://github.com/"):
            webbrowser.open(url)

    # ---- what I remember about you

    def forget_memory(self, text):
        self._a.toolbox.memory.forget_exact(text)
        return self._gui.snapshot()

    def forget_all_memory(self):
        self._a.toolbox.memory.forget("everything")
        return self._gui.snapshot()

    # ---- right-click menu

    def copy_text(self, text):
        from .pc import clipboard_write
        clipboard_write(str(text))

    def paste_text(self):
        from .pc import clipboard_read
        return clipboard_read() or ""

    def read_aloud(self, text):
        if self._a.mouth and str(text).strip():
            self._a.mouth.say(str(text), wait=False)

    # ---- settings

    def save_settings(self, changes):
        a = self._a
        if "wake_threshold" in changes and a.ears and a.ears.personal_wake:
            # Voice training set a personal wake word check: the slider tunes that instead.
            value = float(changes.pop("wake_threshold"))
            a.profile.wake["threshold"] = value
            a.profile.save()
            a.ears.wake_threshold = value
        changes = a.apply_settings(changes)
        if "hologram_momentum" in changes:
            self._gui.holo.set_momentum(changes["hologram_momentum"])
        return self._gui.snapshot()

    def choose_voice(self, voice_id):
        self._a.choose_voice(voice_id)
        self.preview_voice()
        return self._gui.snapshot()

    def preview_voice(self):
        if self._a.mouth:
            name = self._a.cfg["name"]
            threading.Thread(target=self._a.mouth.say, daemon=True, args=(
                f"Good evening. {name} here: all systems are online, and I've taken the liberty "
                f"of checking the weather.",)).start()

    # ---- personalisation

    def add_word(self, word):
        self._a.profile.add_word(word)
        return self._gui.profile_info()

    def remove_word(self, word):
        self._a.profile.remove_word(word)
        return self._gui.profile_info()

    def add_fix(self, heard, meant):
        self._a.profile.add_correction(heard, meant)
        return self._gui.profile_info()

    def remove_fix(self, heard):
        self._a.profile.remove_correction(heard)
        return self._gui.profile_info()

    def fix_message(self, heard, meant, redo=True):
        learned = self._a.fix(heard, meant, redo=bool(redo))
        learned["profile"] = self._gui.profile_info()
        return learned

    def turn_off_personal_wake(self):
        a = self._a
        a.profile.wake = {}
        a.profile.save()
        a.ears.load_wake_word()
        return self._gui.snapshot()

    # ---- voice training

    def training_start(self, apps):
        apps = [a for a in str(apps or "").replace(";", ",").split(",")]
        return self._a.start_training(apps)

    def training_record(self, kind, index):
        return self._a.training_record(kind, int(index))

    def training_finish(self):
        try:
            summary = self._a.finish_training(
                progress=lambda text: self._gui.emit("training_progress", {"text": text}))
            summary["snapshot"] = self._gui.snapshot()
            return summary
        except Exception as e:
            self._gui.log(traceback.format_exc())
            return {"error": str(e)}

    def training_cancel(self):
        self._a.cancel_training()


# ---------------------------------------------------------------- the hologram window

class _UiFiles(http.server.SimpleHTTPRequestHandler):
    """Serves the ui folder (and nothing else) to the hologram window."""
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript", ".html": "text/html; charset=utf-8",
                      ".json": "application/json", ".wasm": "application/wasm"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None

    def log_message(self, *args):
        pass


def serve_ui():
    """Start the file server on a free port of this computer only. Returns (server, base url)."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_UiFiles, directory=str(UI_DIR)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True, name="ui-files").start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def _dialog_result(result):
    if not result:
        return None
    return Path(result if isinstance(result, str) else result[0])


class HoloApi:
    """What the hologram page can call."""

    def __init__(self, holo):
        self._holo = holo

    def ready(self):
        from .shortcut import shortcut_name
        self._holo._page_ready()
        cfg = self._holo.gui.cfg
        return {"brand": shortcut_name(cfg), "momentum": cfg.get("hologram_momentum", 0.7)}

    def save_file(self, name, data):
        import webview
        from .pc import known_folders
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", str(name)).strip() or "hologram.glb"
        ext = Path(name).suffix.lower().lstrip(".") or "glb"
        label = {"glb": "3D model", "stl": "3D printing model"}.get(ext, "File")
        try:
            path = _dialog_result(self._holo.window.create_file_dialog(
                webview.FileDialog.SAVE, directory=str(known_folders()["documents"]), save_filename=name,
                file_types=(f"{label} (*.{ext})",)))
            if not path:
                return None
            if path.suffix.lower() != f".{ext}":
                path = path.with_name(path.name + f".{ext}")
            path.write_bytes(base64.b64decode(data))
            return str(path)
        except Exception as e:
            self._holo.gui.log(f"  [hologram save] {e}")
            return {"error": f"Couldn't save: {e}"}

    def open_file(self):
        import webview
        try:
            path = _dialog_result(self._holo.window.create_file_dialog(
                webview.FileDialog.OPEN, file_types=("3D models (*.glb;*.gltf;*.stl;*.obj)", "All files (*.*)")))
            if not path:
                return None
            if path.stat().st_size > MAX_OPEN_BYTES:
                return {"error": "That file is too big to project (over 200 MB)."}
            return {"name": path.name, "data": base64.b64encode(path.read_bytes()).decode()}
        except Exception as e:
            self._holo.gui.log(f"  [hologram open] {e}")
            return {"error": f"Couldn't open it: {e}"}


class HoloWindow:
    """Jarvis's display for 3D models (hologram.py drives it; ui/holo.html draws it).

    Calls made before the page has loaded are queued and sent, in order, once it's ready."""

    def __init__(self, gui):
        self.gui = gui
        self.window = None
        self._ready = threading.Event()
        self._queue = []
        self._lock = threading.Lock()

    def is_open(self):
        return self.window is not None

    def open(self):
        import webview
        with self._lock:
            existing = self.window
            if not existing:
                self._ready.clear()
                self._queue = []
                w = webview.create_window(
                    f"{self.gui.cfg['name']} · Hologram", url=self.gui.ui_url + "holo.html", js_api=HoloApi(self),
                    width=1000, height=720, min_size=(560, 420), background_color="#020409")
                w.events.closed += functools.partial(self._closed, w)
                self.window = w
        if existing:  # already open: bring it to the front
            try:
                existing.restore()
                existing.show()
            except Exception:
                pass

    def _closed(self, w):
        # runs on the window's own thread: no lock here, so it can never wait on a call in progress
        if self.window is w:
            self.window = None
            self._ready.clear()

    def _page_ready(self):
        with self._lock:
            self._ready.set()
            queue, self._queue = self._queue, []
            for code in queue:
                self._run(code)

    def _run(self, code):
        try:
            self.window.run_js(code)
        except Exception as e:
            self.gui.log(f"  [hologram window] {e}")

    def _js(self, fn, *args):
        code = f"window.holo.{fn}({', '.join(json.dumps(a) for a in args)})"
        with self._lock:
            if not self.window:
                return
            if not self._ready.is_set():
                self._queue.append(code)
            else:
                self._run(code)

    def close(self):
        with self._lock:
            w, self.window = self.window, None
            self._ready.clear()
        if w:
            try:
                w.destroy()
            except Exception:
                pass

    # ---- what hologram.py calls

    def begin(self, title):
        self.open()
        self._js("begin", title)

    def set_title(self, title):
        self._js("setTitle", title)

    def add_part(self, part):
        self._js("addPart", part)

    def progress(self, info):
        self._js("progress", info)

    def finish(self, info):
        self._js("finish", info)

    def fail(self, text):
        self._js("fail", text)

    def view(self, action, value=None):
        if action == "close":
            self.close()
            return True
        if action == "focus":  # needs an answer: which part (if any) it found
            if not self._ready.wait(5) or not self.window:
                return None
            try:
                return self.window.evaluate_js(f"window.holo.view('focus', {json.dumps(value)})")
            except Exception:
                return None
        self._js("view", action, value)
        return True

    def set_momentum(self, value):
        self._js("setMomentum", value)  # (a window opened later gets it when it loads)

    def show(self, spec):
        """Open the window and draw a model that's already been designed."""
        self.open()
        if spec:
            self._js("begin", spec["title"])
            for part in spec["parts"]:
                self._js("addPart", part)
            self._js("finish", {"title": spec["title"], "parts": len(spec["parts"]), "seconds": None})


# ---------------------------------------------------------------- the main window

class Gui:
    def __init__(self, cfg):
        self.cfg = cfg
        self.assistant = None
        self.window = None
        self.error = None
        self.notices = []
        self.ui_url = None
        self.restart = False
        self._loaded = threading.Event()
        self.bridge = Bridge(self)
        self.holo = HoloWindow(self)

    # ---- plumbing

    def log(self, *parts):
        text = " ".join(str(p) for p in parts)
        print(text, flush=True)
        if "[!]" in text:
            notice = " ".join(line.strip() for line in text.strip().splitlines()).replace("[!] ", "")
            self.notices.append(notice)
            self.emit("notice", {"text": notice})

    def emit(self, kind, data):
        if not self._loaded.is_set() or not self.window:
            return
        try:
            self.window.run_js(f"window.onJarvis && window.onJarvis({json.dumps(kind)}, {json.dumps(data)})")
        except Exception:
            pass  # window closing

    def profile_info(self):
        p = self.assistant.profile
        return {"vocabulary": p.vocabulary, "corrections": p.corrections, "trained": p.trained,
                "personal_wake": bool(self.assistant.ears and self.assistant.ears.personal_wake)}

    def snapshot(self):
        """Everything the page needs to draw itself."""
        a = self.assistant
        info = {"name": self.cfg["name"], "ready": a is not None, "error": self.error, "notices": self.notices,
                "settings": {k: self.cfg.get(k) for k in SETTING_KEYS},
                "protocols": sorted(self.cfg.get("protocols") or {}), "version": __version__}
        if not a:
            return info
        from .ears import list_input_devices
        from .config import MODELS_DIR
        info.update({
            "memory": [f["text"] for f in a.toolbox.memory.facts],
            "state": a.state,
            "has_mic": a.ears is not None,
            "mic_name": getattr(a.ears, "mic_name", None),
            "muted": bool(a.ears and a.ears.muted),
            "voices": a.mouth.voices() if a.mouth else [],
            "voice_id": a.mouth.current_voice_id() if a.mouth else "",
            "mics": list_input_devices(print_fn=None),
            "whisper_models": sorted(p.name for p in (MODELS_DIR / "whisper").iterdir()
                                     if (p / "model.bin").exists()),
            "wake_threshold": a.ears.wake_threshold if a.ears else None,
            "profile": self.profile_info(),
            "slash": a.slash.catalog(),
        })
        return info

    def open_hologram(self):
        h = self.assistant and self.assistant.holograms
        if h and h.spec and not h.busy.is_set():
            self.holo.show(h.spec)  # the last model Jarvis made
        else:
            self.holo.open()

    # ---- lifecycle

    def _on_loaded(self):
        self._loaded.set()
        self._listen_for_drops()

    def _listen_for_drops(self):
        """pywebview only says where a dropped file is on disk to a drop listener on the Python side,
        so listen here and tell the page (it waits for this: "attaching files" in index.html)."""
        try:
            from webview.dom import DOMEventHandler
            self.window.dom.document.events.drop += DOMEventHandler(self._on_drop)
        except Exception as e:  # the page then sends dropped files by their contents (up to 50 MB)
            self.log(f"  [file] can't get dropped files' locations: {e}")

    def _on_drop(self, event):
        files = (event.get("dataTransfer") or {}).get("files") or []
        found = [[f.get("name", ""), f.get("pywebviewFullPath", "")] for f in files if isinstance(f, dict)]
        try:
            self.window.run_js(f"window.jarvisDropPaths && window.jarvisDropPaths({json.dumps(found)})")
        except Exception:
            pass  # window closing

    def _on_closing(self):
        threading.Thread(target=self._close_everything, daemon=True).start()

    def _close_everything(self, unload=True):
        self.holo.close()
        if self.assistant:
            self.assistant.shutdown(unload=unload)

    def exit(self, restart=False):
        """Jarvis was asked to close (or restart) itself: called once the goodbye has been said."""
        self.restart = restart
        self._close_everything(unload=not restart)
        try:
            self.window.destroy()
        except Exception:
            pass

    def start_assistant(self):
        """Runs in the background once the window is up: load the models, then listen."""
        from .assistant import Assistant
        from .brain import BrainUnavailable
        self._loaded.wait(15)
        try:
            try:
                self.assistant = Assistant(self.cfg, on_event=self.emit, log=self.log)
            except BrainUnavailable:
                raise
            except Exception as e:  # e.g. no microphone: still usable as a chat window
                self.log(traceback.format_exc())
                self.log(f"[!] Voice input isn't available ({e}). You can still type to {self.cfg['name']}.")
                self.assistant = Assistant(self.cfg, on_event=self.emit, log=self.log, voice=False)
        except Exception as e:
            self.error = str(e)
            self.log(traceback.format_exc())
            self.emit("fatal", {"text": self.error})
            return
        a = self.assistant
        a.on_exit = self.exit
        a.can_restart = True
        a.attach_display(self.holo)
        self.emit("ready", self.snapshot())
        if self.cfg.get("update_notice", True):
            threading.Thread(target=self._tell_about_updates, daemon=True, name="update-check").start()
        if a.ears:
            a.run_voice()
        else:
            a.set_state("idle")

    def _tell_about_updates(self):
        from .updates import check
        info = check()
        if info and info["available"]:
            self.log(f"  [update] {info['current']} -> {info['latest']}: {info['summary']}")
            self.emit("update", info)


def _log_to_file():
    """Started without a console (pythonw), output goes to jarvis.log instead."""
    if sys.stdout is None or sys.stderr is None:
        f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        f.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ===\n")
        sys.stdout = sys.stderr = f


def _start_again():
    """'Restart yourself': start a fresh copy of Jarvis (the window, no console)."""
    exe = Path(sys.executable)
    if exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe), "-m", "jarvis", *sys.argv[1:]], cwd=str(ROOT), creationflags=flags, close_fds=True)


def run_gui(cfg):
    _log_to_file()
    import webview
    from .shortcut import icon_path, use_app_id
    use_app_id()  # the taskbar shows Jarvis's icon, not Python's
    try:
        icon = str(icon_path())
    except Exception:
        icon = None
    gui = Gui(cfg)
    _, gui.ui_url = serve_ui()
    gui.window = webview.create_window(
        cfg["name"], html=UI_PATH.read_text(encoding="utf-8"), js_api=gui.bridge,
        width=440, height=740, min_size=(380, 600), background_color="#05070c")
    gui.window.events.loaded += gui._on_loaded
    gui.window.events.closing += gui._on_closing
    webview.start(gui.start_assistant, private_mode=True, icon=icon)
    if gui.restart:
        _start_again()
