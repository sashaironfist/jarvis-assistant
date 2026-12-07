"""Move your Jarvis to another PC: export your profile (settings, voice training, icon) to one zip,
and import it on the other side. The AI and speech models aren't in the zip: setup downloads the
ones your settings name, so after importing, run setup once."""

import datetime
import shutil
import zipfile
from pathlib import Path

from .config import PROFILE_DIR, load_config

SKIP = {"diagnostics"}   # logs from diagnostics runs: specific to this PC
NOTE = """This is an export of a Jarvis profile: settings, voice training and icon.

To use it on another PC:
1. Download Jarvis and run setup.bat there.
2. In the Jarvis folder, run:  start.bat --import-setup "{name}"
3. Run setup.bat again: it downloads the AI models and voice your settings use.

It holds your voice training, so keep it private.
"""


def desktop():
    home = Path.home()
    for folder in (home / "Desktop", home / "OneDrive" / "Desktop"):
        if folder.is_dir():
            return folder
    return home


def export_setup(dest=None, profile_dir=PROFILE_DIR, now=None):
    """Zip the profile folder; returns the zip's path."""
    profile_dir = Path(profile_dir)
    if not profile_dir.is_dir() or not any(profile_dir.iterdir()):
        raise FileNotFoundError("There's no profile to export yet: change a setting or train your voice first.")
    stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d_%H-%M")
    dest = Path(dest) if dest else desktop()
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"Jarvis-setup-{stamp}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for file in sorted(profile_dir.rglob("*")):
            rel = file.relative_to(profile_dir)
            if file.is_file() and rel.parts[0] not in SKIP:
                z.write(file, Path("profile") / rel)
        cfg = load_config()
        z.writestr("README.txt", NOTE.format(name=path.name) + "\nModels it uses: " +
                   ", ".join(m for m in (cfg["llm_model"], cfg.get("hologram_model")) if m) +
                   f"\nVoice: {cfg.get('piper_voice', '')}\n")
    return path


def import_setup(zip_path, profile_dir=PROFILE_DIR, now=None):
    """Unpack an export into the profile folder (the old one is kept as profile-before-import-...).
    Returns (files restored, where the old profile went or None)."""
    profile_dir = Path(profile_dir)
    with zipfile.ZipFile(zip_path) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        files = []
        for m in members:
            parts = Path(m.filename.replace("\\", "/")).parts
            if parts[:1] != ("profile",):
                continue
            if len(parts) < 2 or any(p in ("..", "") or ":" in p for p in parts):
                raise ValueError(f"Unsafe path in the zip: {m.filename}")
            files.append((m, Path(*parts[1:])))
        if not files:
            raise ValueError("That zip isn't a Jarvis setup export (it has no profile folder).")
        kept = None
        if profile_dir.is_dir() and any(profile_dir.iterdir()):
            stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
            kept = profile_dir.with_name(f"profile-before-import-{stamp}")
            shutil.move(str(profile_dir), str(kept))
        profile_dir.mkdir(parents=True, exist_ok=True)
        for m, rel in files:
            target = profile_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    return len(files), kept
