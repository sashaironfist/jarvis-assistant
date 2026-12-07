"""PC helpers behind Jarvis's tools: system status, files, windows, clipboard, typing, cleanup.

Everything here uses Windows' own APIs or built-in tools, so nothing extra is installed.
"""

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000
kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32


def powershell(script, env_extra=None, timeout=30):
    """Run PowerShell hidden. Returns (exit code, output, errors)."""
    env = dict(os.environ, **(env_extra or {}))
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + script],
        capture_output=True, timeout=timeout, env=env, creationflags=CREATE_NO_WINDOW,
    )
    decode = lambda b: b.decode("utf-8", errors="replace").strip()
    return result.returncode, decode(result.stdout), decode(result.stderr)


def human_bytes(n):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def human_duration(seconds):
    seconds = int(seconds)
    parts = []
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{n} {unit}{'s' if n != 1 else ''}")
    return " ".join(parts[:2]) or "less than a minute"


# ---------------------------------------------------------------- system status

class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


def cpu_percent(interval=0.5):
    def times():
        idle, kern, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        val = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
        return val(idle), val(kern) + val(user)  # kernel time includes idle
    i1, t1 = times()
    time.sleep(interval)
    i2, t2 = times()
    busy = (t2 - t1) - (i2 - i1)
    return max(0.0, min(100.0, 100.0 * busy / max(1, t2 - t1)))


def memory():
    m = _MemoryStatus()
    m.dwLength = ctypes.sizeof(m)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullTotalPhys - m.ullAvailPhys, m.ullTotalPhys


def drives():
    """[(letter, free, total)] for fixed disks."""
    found, mask = [], kernel32.GetLogicalDrives()
    for i in range(26):
        if mask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            if kernel32.GetDriveTypeW(root) == 3:  # DRIVE_FIXED
                try:
                    usage = shutil.disk_usage(root)
                    found.append((chr(65 + i), usage.free, usage.total))
                except OSError:
                    pass
    return found


def battery():
    s = PowerStatus()
    kernel32.GetSystemPowerStatus(ctypes.byref(s))
    if s.BatteryLifePercent == 255:
        return None
    return s.BatteryLifePercent, s.ACLineStatus == 1


def uptime_seconds():
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return kernel32.GetTickCount64() / 1000


def local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return None


def online(host="1.1.1.1", port=443, timeout=2.0):
    start = time.time()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.time() - start) * 1000)
    except OSError:
        return None


def top_processes(by="cpu", count=5):
    """The busiest apps right now: [{"name", "cpu" (percent), "memory" (bytes)}]."""
    script = (
        "$a = @{}; Get-Process | ForEach-Object { $a[$_.Id] = $_.CPU }; Start-Sleep -Milliseconds 700; "
        "$n = [Environment]::ProcessorCount; "
        "Get-Process | Where-Object { $_.Id -ne 0 -and $_.ProcessName -ne 'Idle' } | ForEach-Object { "
        "[pscustomobject]@{ name = $_.ProcessName; memory = $_.WorkingSet64; "
        "cpu = if ($a.ContainsKey($_.Id) -and $_.CPU) { [math]::Round(($_.CPU - $a[$_.Id]) / 0.7 / $n * 100, 1) } else { 0 } } "
        "} | Group-Object name | ForEach-Object { [pscustomobject]@{ name = $_.Name; "
        "cpu = ($_.Group | Measure-Object cpu -Sum).Sum; memory = ($_.Group | Measure-Object memory -Sum).Sum } } "
        "| ConvertTo-Json -Compress"
    )
    _, out, _ = powershell(script, timeout=20)
    data = json.loads(out) if out else []
    data = [data] if isinstance(data, dict) else data
    key = "memory" if by == "memory" else "cpu"
    return sorted(data, key=lambda p: p.get(key) or 0, reverse=True)[:count]


def friendly_process(name):
    return {"msedgewebview2": "Edge WebView", "pythonw": "Python", "ollama": "Ollama (my brain)",
            "ollama_llama_server": "Ollama (my brain)", "MsMpEng": "Windows Defender"}.get(name, name)


# ---------------------------------------------------------------- keyboard, windows, typing

VK_LWIN, VK_SHIFT, VK_MENU, VK_TAB, VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN, VK_F4 = (
    0x5B, 0x10, 0x12, 0x09, 0x25, 0x26, 0x27, 0x28, 0x73)
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4


def hotkey(*keys):
    for k in keys:
        user32.keybd_event(k, 0, 0, 0)
    for k in reversed(keys):
        user32.keybd_event(k, 0, KEYEVENTF_KEYUP, 0)


def foreground_is_mine():
    hwnd = user32.GetForegroundWindow()
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


class _KeybdInput(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _Input(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KeybdInput), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def type_text(text):
    """Type text into whatever window has focus, as if from the keyboard."""
    for ch in text:
        code = ord(ch)
        if ch == "\n":
            hotkey(0x0D)
            continue
        events = (_Input * 2)()
        for i, flags in enumerate((KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)):
            events[i].type = 1  # INPUT_KEYBOARD
            events[i].ki = _KeybdInput(0, code, flags, 0, None)
        user32.SendInput(2, events, ctypes.sizeof(_Input))
        time.sleep(0.004)


# ---------------------------------------------------------------- files and folders

def known_folders():
    home = Path.home()
    folders = {"home": home, "desktop": home / "Desktop", "documents": home / "Documents",
               "downloads": home / "Downloads", "pictures": home / "Pictures", "music": home / "Music",
               "videos": home / "Videos", "screenshots": home / "Pictures" / "Screenshots",
               "temp": Path(os.environ.get("TEMP", home)), "appdata": Path(os.environ.get("APPDATA", home))}
    try:  # follow OneDrive / moved folders
        from win32com.shell import shell, shellcon
        for key, csidl in (("desktop", shellcon.CSIDL_DESKTOPDIRECTORY), ("documents", shellcon.CSIDL_PERSONAL),
                           ("pictures", shellcon.CSIDL_MYPICTURES), ("music", shellcon.CSIDL_MYMUSIC),
                           ("videos", shellcon.CSIDL_MYVIDEO)):
            folders[key] = Path(shell.SHGetFolderPath(0, csidl, None, 0))
    except Exception:
        pass
    return folders


SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "$recycle.bin", "appdata", ".gradle", ".cache"}


def find_files(query, limit=5, seconds=4.0):
    """Search your usual folders for files whose name contains every word asked for."""
    words = [w for w in re.split(r"[\s_.-]+", query.lower()) if w]
    folders = known_folders()
    roots = [folders[k] for k in ("desktop", "documents", "downloads", "pictures", "videos", "music") if k in folders]
    hits, deadline, seen = [], time.time() + seconds, set()
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            if dirpath.count(os.sep) - str(root).count(os.sep) >= 5:
                dirnames[:] = []
            for name in filenames + dirnames:
                low = name.lower()
                if all(w in low for w in words):
                    full = os.path.join(dirpath, name)
                    if full not in seen:
                        seen.add(full)
                        try:
                            mtime = os.path.getmtime(full)
                        except OSError:
                            mtime = 0
                        exact = os.path.splitext(low)[0] == " ".join(words)
                        hits.append((not exact, -mtime, full))
            if time.time() > deadline:
                break
        if time.time() > deadline:
            break
    return [h[2] for h in sorted(hits)[:limit]]


# ---------------------------------------------------------------- clipboard

def clipboard_read():
    import win32clipboard as cb
    cb.OpenClipboard()
    try:
        return cb.GetClipboardData(cb.CF_UNICODETEXT) if cb.IsClipboardFormatAvailable(cb.CF_UNICODETEXT) else ""
    finally:
        cb.CloseClipboard()


def clipboard_write(text):
    import win32clipboard as cb
    cb.OpenClipboard()
    try:
        cb.EmptyClipboard()
        cb.SetClipboardData(cb.CF_UNICODETEXT, text)
    finally:
        cb.CloseClipboard()


# ---------------------------------------------------------------- cleanup

def clean_temp(min_age_hours=24):
    """Delete temporary files older than a day (anything in use is skipped). Returns bytes freed."""
    temp = Path(os.environ.get("TEMP", ""))
    if not temp.is_dir() or len(str(temp)) < 10:
        return 0
    cutoff, freed = time.time() - min_age_hours * 3600, 0
    for dirpath, dirnames, filenames in os.walk(temp, topdown=False):
        for name in filenames:
            p = os.path.join(dirpath, name)
            try:
                st = os.stat(p)
                if st.st_mtime < cutoff:
                    os.remove(p)
                    freed += st.st_size
            except OSError:
                pass
        if dirpath != str(temp):
            try:
                os.rmdir(dirpath)  # only succeeds if empty
            except OSError:
                pass
    return freed


class _RecycleInfo(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_bin():
    info = _RecycleInfo()
    info.cbSize = ctypes.sizeof(info)
    shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
    return info.i64NumItems, info.i64Size


def empty_recycle_bin():
    # no confirmation dialog (Jarvis already asked), no progress window, no sound
    return shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)


# ---------------------------------------------------------------- screen

def screenshot(folder):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("Jarvis %Y-%m-%d %H-%M-%S.png")
    script = (
        "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; "
        "Add-Type -Name D -Namespace W -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool SetProcessDPIAware();'; "
        "[void][W.D]::SetProcessDPIAware(); "
        "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
        "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
        "$g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size); "
        "$bmp.Save($env:J_PATH, [System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $bmp.Dispose()"
    )
    code, _, err = powershell(script, {"J_PATH": str(path)}, timeout=20)
    if code != 0 or not path.exists():
        raise RuntimeError(err or "the screen couldn't be captured")
    return path


def screen_jpeg(max_width=1280):
    """The main screen as a small JPEG (bytes), for the AI to look at. Never saved anywhere."""
    import win32con
    import win32gui
    import win32ui
    ctypes.windll.user32.SetProcessDPIAware()
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    desktop = win32gui.GetDesktopWindow()
    src = win32gui.GetWindowDC(desktop)
    src_dc = win32ui.CreateDCFromHandle(src)
    mem_dc = src_dc.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    try:
        bmp.CreateCompatibleBitmap(src_dc, w, h)
        mem_dc.SelectObject(bmp)
        mem_dc.BitBlt((0, 0), (w, h), src_dc, (0, 0), win32con.SRCCOPY)
        pixels = bmp.GetBitmapBits(True)
    finally:
        mem_dc.DeleteDC()
        src_dc.DeleteDC()
        win32gui.ReleaseDC(desktop, src)
        win32gui.DeleteObject(bmp.GetHandle())
    import numpy as np
    return jpeg_from_pixels(np.frombuffer(pixels, dtype=np.uint8).reshape(h, w, 4), "bgra", max_width)


def jpeg_from_pixels(array, fmt="rgb24", max_side=1280):
    """Encode an image (a numpy array) as a JPEG no bigger than max_side, using PyAV (comes with the
    speech recogniser), so no extra image library is needed."""
    import av
    frame = av.VideoFrame.from_ndarray(array, format=fmt)
    return jpeg_from_frame(frame, max_side)


def jpeg_from_frame(frame, max_side=1280):
    import av
    scale = min(1.0, max_side / max(frame.width, frame.height))
    w, h = max(2, int(frame.width * scale) // 2 * 2), max(2, int(frame.height * scale) // 2 * 2)
    small = frame.reformat(width=w, height=h, format="yuvj420p")
    codec = av.CodecContext.create("mjpeg", "w")
    codec.width, codec.height, codec.pix_fmt = w, h, "yuvj420p"
    codec.options = {"qscale": "5"}
    codec.flags |= av.codec.context.Flags.qscale if hasattr(av.codec.context, "Flags") else 0
    data = b"".join(bytes(p) for p in codec.encode(small))
    data += b"".join(bytes(p) for p in codec.encode(None))
    return data


def working_window():
    """(title, program) of the window the user is working in: the top one that isn't Jarvis.
    None if there isn't one (just the desktop)."""
    me, hwnd = os.getpid(), user32.GetTopWindow(None)
    skip = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}
    for _ in range(400):
        if not hwnd:
            return None
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) and not user32.GetWindow(hwnd, 4):  # 4 = owner
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            title = ctypes.create_unicode_buffer(300)
            user32.GetWindowTextW(hwnd, title, 300)
            cls = ctypes.create_unicode_buffer(100)
            user32.GetClassNameW(hwnd, cls, 100)
            cloaked = wt.DWORD()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # hidden UWP windows
            if pid.value != me and title.value.strip() and cls.value not in skip and not cloaked.value:
                return title.value.strip(), _program_name(pid.value)
        hwnd = user32.GetWindow(hwnd, 2)  # 2 = the next window down
    return None


def _program_name(pid):
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(400), wt.DWORD(400)
        if ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return friendly_process(Path(buf.value).name)
        return ""
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def set_brightness(level=None, step=None):
    """Laptop screens only. Returns the new level, or None if the screen can't be dimmed."""
    code, out, _ = powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness "
                              "-ErrorAction Stop | Select-Object -First 1).CurrentBrightness", timeout=15)
    if code != 0 or not out.strip().isdigit():
        return None
    current = int(out.strip())
    new = max(0, min(100, int(level) if level is not None else current + (step or 0)))
    code, _, _ = powershell("Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
                            f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={new}}}",
                            timeout=15)
    return new if code == 0 else None


# ---------------------------------------------------------------- web lookups

USER_AGENT = "JarvisVoiceAssistant/0.2 (personal, open-source voice assistant)"


def wikipedia_summary(topic, sentences=3):
    """A short summary from Wikipedia. Returns (title, text) or None."""
    def get(url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    search = get("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch="
                 + urllib.parse.quote(topic))
    results = search.get("query", {}).get("search", [])
    if not results:
        return None
    title = results[0]["title"]
    page = get("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")))
    text = page.get("extract", "")
    parts = re.split(r"(?<=[.!?])\s+", text)
    return title, " ".join(parts[:sentences])
