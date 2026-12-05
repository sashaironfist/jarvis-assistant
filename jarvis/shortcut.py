"""A desktop shortcut for Jarvis, with an icon made from any picture (or a built-in orb icon).

    python -m jarvis --make-shortcut                     uses profile/icon.ico, or draws a default icon
    python -m jarvis --make-shortcut --icon picture.png  turns your picture into the icon first

Icons are made with Windows' own graphics library, so nothing extra is installed.
Your icon lives in the profile folder, which is never uploaded.
"""

import ctypes
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from .config import PROFILE_DIR, ROOT

APP_ID = "JarvisAssistant.Jarvis"
CUSTOM_ICON = PROFILE_DIR / "icon.ico"
DEFAULT_ICON = PROFILE_DIR / "default-icon.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
CREATE_NO_WINDOW = 0x08000000

# Draws each size from the picture (or the default orb), optionally as a circle, and saves PNGs.
_DRAW = r"""
Add-Type -AssemblyName System.Drawing
$ErrorActionPreference = 'Stop'
$out = $env:J_OUT
$circle = $env:J_CIRCLE -eq '1'
if ($env:J_SRC) {
    $src = [System.Drawing.Image]::FromFile($env:J_SRC)
    if ($env:J_CROP) { $c = $env:J_CROP.Split(',') | ForEach-Object { [int]$_ } }
    else { $s = [Math]::Min($src.Width, $src.Height); $c = @([int](($src.Width - $s) / 2), [int](($src.Height - $s) / 2), $s, $s) }
} else {
    # The default icon: Jarvis's orb (dark disc, cyan rings, glowing core).
    $src = New-Object System.Drawing.Bitmap 512, 512
    $g = [System.Drawing.Graphics]::FromImage($src)
    $g.SmoothingMode = 'AntiAlias'
    $g.Clear([System.Drawing.Color]::FromArgb(0, 0, 0, 0))
    $g.FillEllipse((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 5, 9, 16))), 8, 8, 496, 496)
    $cyan = [System.Drawing.Color]::FromArgb(255, 60, 200, 240)
    $pen = New-Object System.Drawing.Pen $cyan, 14
    foreach ($a in 0, 90, 180, 270) { $g.DrawArc($pen, 44, 44, 424, 424, $a + 12, 66) }
    $thin = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(150, 60, 200, 240)), 5
    $g.DrawEllipse($thin, 92, 92, 328, 328)
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddEllipse(148, 148, 216, 216)
    $glow = New-Object System.Drawing.Drawing2D.PathGradientBrush $path
    $glow.CenterPoint = New-Object System.Drawing.PointF 230, 220
    $glow.CenterColor = [System.Drawing.Color]::White
    $glow.SurroundColors = @([System.Drawing.Color]::FromArgb(255, 20, 120, 170))
    $g.FillPath($glow, $path)
    $g.Dispose()
    $c = @(0, 0, 512, 512)
}
$attrs = New-Object System.Drawing.Imaging.ImageAttributes
$attrs.SetWrapMode([System.Drawing.Drawing2D.WrapMode]::TileFlipXY)
foreach ($n in $env:J_SIZES.Split(',')) {
    $n = [int]$n
    $tmp = New-Object System.Drawing.Bitmap $n, $n
    $g = [System.Drawing.Graphics]::FromImage($tmp)
    $g.InterpolationMode = 'HighQualityBicubic'; $g.PixelOffsetMode = 'HighQuality'; $g.CompositingQuality = 'HighQuality'
    $g.DrawImage($src, (New-Object System.Drawing.Rectangle 0, 0, $n, $n), $c[0], $c[1], $c[2], $c[3], [System.Drawing.GraphicsUnit]::Pixel, $attrs)
    $g.Dispose()
    if ($circle) {
        $round = New-Object System.Drawing.Bitmap $n, $n
        $g = [System.Drawing.Graphics]::FromImage($round)
        $g.SmoothingMode = 'AntiAlias'; $g.PixelOffsetMode = 'HighQuality'
        $g.FillEllipse((New-Object System.Drawing.TextureBrush $tmp), 0, 0, $n, $n)
        $g.Dispose(); $tmp.Dispose(); $tmp = $round
    }
    $tmp.Save((Join-Path $out "$n.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $tmp.Dispose()
}
"""


def make_icon(dest, source=None, crop=None, circle=False):
    """Write a multi-size .ico. crop is (x, y, width, height) in the picture; default: centre square."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, J_OUT=tmp, J_SIZES=",".join(map(str, SIZES)),
                   J_SRC=str(Path(source).resolve()) if source else "",
                   J_CROP=",".join(str(int(v)) for v in crop) if crop else "",
                   J_CIRCLE="1" if (circle or not source) else "0")
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _DRAW],
                                capture_output=True, env=env, creationflags=CREATE_NO_WINDOW, timeout=60)
        if result.returncode != 0:
            raise RuntimeError("Couldn't make the icon: " + result.stderr.decode("utf-8", "replace").strip())
        images = [(n, (Path(tmp) / f"{n}.png").read_bytes()) for n in SIZES]
    # .ico = a small directory, then one PNG per size (Windows Vista and later read PNG icons)
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for n, png in images:
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), offset + len(blobs))
        blobs += png
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(header + entries + blobs)
    return dest


def icon_path():
    """Your icon if you made one, otherwise the default orb (drawn the first time it's needed)."""
    if CUSTOM_ICON.exists():
        return CUSTOM_ICON
    if not DEFAULT_ICON.exists():
        make_icon(DEFAULT_ICON)
    return DEFAULT_ICON


def shortcut_name(cfg):
    letters = "".join(ch for ch in cfg["name"] if ch.isalnum()).upper()
    return ".".join(letters) + "." if letters else "Jarvis"


def create_shortcut(cfg, icon=None):
    """Put a shortcut on the desktop that opens the Jarvis window (no console)."""
    import pythoncom
    from win32com.client import Dispatch
    from win32com.propsys import propsys, pscon
    from win32com.shell import shellcon

    icon = Path(icon) if icon else icon_path()
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    shell = Dispatch("WScript.Shell")
    path = Path(shell.SpecialFolders("Desktop")) / (shortcut_name(cfg) + ".lnk")
    link = shell.CreateShortcut(str(path))
    link.TargetPath = str(pythonw)
    link.Arguments = "-m jarvis"
    link.WorkingDirectory = str(ROOT)
    link.IconLocation = f"{icon},0"
    link.Description = f"{cfg['name']}: your private voice assistant"
    link.Save()
    # Same app ID as the running window, so the taskbar shows this icon and groups it properly.
    try:
        store = propsys.SHGetPropertyStoreFromParsingName(str(path), None, shellcon.GPS_READWRITE,
                                                          propsys.IID_IPropertyStore)
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR))
        store.Commit()
    except Exception:
        pass
    return path


def use_app_id():
    """Tell Windows the running window belongs to the 'Jarvis' app, not to Python."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
