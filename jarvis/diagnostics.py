"""System diagnostics: SFC, DISM and CHKDSK with admin rights, plus a quick network check.

Windows asks you to approve admin rights (its usual prompt). The scan then runs in its own
window with progress bars, Jarvis follows along, and tells you the result when it's done.
Logs are kept in profile/diagnostics/ (the last few runs).
"""

import ctypes
import ctypes.wintypes as wt
import datetime
import json
import re
import shutil
import socket
import subprocess
import threading
import time

from .config import PROFILE_DIR
from .pc import CREATE_NO_WINDOW, local_ip, online

RUNS_DIR = PROFILE_DIR / "diagnostics"
KEEP_RUNS = 5

STEPS = {
    "dism": {"label": "DISM Windows image repair", "exe": "DISM.exe",
             "args": "/Online /Cleanup-Image /RestoreHealth", "percent": r"(\d+(?:\.\d+)?)%"},
    "sfc": {"label": "System File Checker", "exe": "sfc.exe", "args": "/scannow",
            "percent": r"(\d+)\s*%\s*complete"},
    "chkdsk": {"label": "Disk check", "exe": "chkdsk.exe", "args": "C: /scan", "percent": r"Total:\s*(\d+)\s*%"},
}
# DISM first: it repairs the store that SFC uses to fix files.
KINDS = {"light": ["sfc"], "deep": ["dism", "sfc"], "sfc": ["sfc"], "dism": ["dism"], "disk": ["chkdsk"]}
KIND_NAMES = {"light": "Light system diagnostics", "deep": "Deep system diagnostics", "sfc": "SFC diagnostics",
              "dism": "DISM diagnostics", "disk": "Disk diagnostics"}

# Runs elevated: each step's output goes to <id>.log (Jarvis reads it), with progress bars here too.
RUNNER = r"""
param([string]$Dir)
$host.UI.RawUI.WindowTitle = 'J.A.R.V.I.S. // System diagnostics'
try { $host.UI.RawUI.BackgroundColor = 'Black'; Clear-Host } catch {}
$plan = Get-Content (Join-Path $Dir 'plan.json') -Raw | ConvertFrom-Json
function Read-Log($path) {
  try {
    $fs = [IO.File]::Open($path, 'Open', 'Read', 'ReadWrite'); $ms = New-Object IO.MemoryStream
    $fs.CopyTo($ms); $fs.Close(); $b = $ms.ToArray()
    if ($b.Length -gt 3 -and ($b[1] -eq 0 -or $b[3] -eq 0)) { [Text.Encoding]::Unicode.GetString($b) } else { [Text.Encoding]::Default.GetString($b) }
  } catch { '' }
}
Write-Host ''
Write-Host '   J . A . R . V . I . S .    S Y S T E M   D I A G N O S T I C S' -ForegroundColor Cyan
Write-Host ('   ' + ('=' * 62)) -ForegroundColor DarkCyan
Write-Host ('   ' + $plan.title + '. Keep this window open; I will report back when it is done.') -ForegroundColor Gray
Write-Host ''
$i = 0
foreach ($s in $plan.steps) {
  $i++
  Write-Host ('   [{0}/{1}]  {2}' -f $i, $plan.steps.Count, $s.label) -ForegroundColor White
  $log = Join-Path $Dir ($s.id + '.log')
  $p = Start-Process -FilePath $s.exe -ArgumentList $s.args -RedirectStandardOutput $log -NoNewWindow -PassThru
  $null = $p.Handle
  while (-not $p.HasExited) {
    Start-Sleep -Milliseconds 800
    $m = [regex]::Matches((Read-Log $log), $s.percent)
    if ($m.Count) {
      $pct = [math]::Min(100, [double]$m[$m.Count - 1].Groups[1].Value)
      Write-Progress -Id 1 -Activity ('J.A.R.V.I.S.  //  ' + $s.label) -Status ('{0:N0}% complete' -f $pct) -PercentComplete $pct
    }
  }
  $p.WaitForExit()
  Write-Progress -Id 1 -Activity $s.label -Completed
  Set-Content -Path (Join-Path $Dir ($s.id + '.exit')) -Value $p.ExitCode
  Write-Host ('          finished (code {0})' -f $p.ExitCode) -ForegroundColor DarkGray
}
Set-Content -Path (Join-Path $Dir 'done') -Value 'ok'
Write-Host ''
Write-Host '   Diagnostics complete. J.A.R.V.I.S. will tell you the results.' -ForegroundColor Cyan
Start-Sleep -Seconds 12
"""


def read_log(path):
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    if len(raw) > 3 and (raw[1] == 0 or raw[3] == 0):  # sfc writes UTF-16 when redirected
        text = raw.decode("utf-16-le", errors="replace")
    else:
        text = raw.decode("oem", errors="replace")  # console tools write in the OEM code page
    return text.replace("\x00", "").replace("\r\n", "\n")


def last_percent(step, text):
    found = re.findall(STEPS[step]["percent"], text)
    return min(100.0, float(found[-1])) if found else None


def summarize(step, text, exit_code):
    """Turn a tool's output into one or two spoken sentences."""
    t = " ".join(text.split())
    low = t.lower()
    if "must be an administrator" in low or "elevated permissions" in low or "administrator privileges" in low:
        return f"{STEPS[step]['label']} needs admin rights, and didn't get them."
    if step == "sfc":
        if "did not find any integrity violations" in low:
            return "System File Checker found no problems."
        if "successfully repaired" in low:
            return "System File Checker found corrupt files and repaired them. A restart would be wise."
        if "unable to fix some of them" in low:
            return ("System File Checker found corrupt files it couldn't fix. Deep system diagnostics, "
                    "which runs DISM first, should sort that out.")
        if "system repair pending" in low:
            return "A system repair is waiting for a restart. Restart, then run diagnostics again."
        if "could not perform the requested operation" in low:
            return "System File Checker couldn't run the scan. Try again after a restart."
    elif step == "dism":
        if "the restore operation completed successfully" in low:
            return "DISM checked the Windows image and repaired anything it needed to."
        if "source files could not be found" in low:
            return "DISM couldn't get its repair files. Check your internet connection and try again."
        error = re.search(r"error:\s*(0x[0-9a-f]+|\d+)", low)
        if error:
            return f"DISM stopped with error {error.group(1)}."
        if "operation completed successfully" in low:
            return "DISM finished without problems."
    elif step == "chkdsk":
        if "found no problems" in low:
            return "The disk check found no problems."
        if "found problems" in low or "errors found" in low:
            return ("The disk check found problems. A full repair needs a restart: "
                    "run chkdsk C: /f in an admin terminal.")
    label = STEPS[step]["label"]
    lines = [l.strip() for l in text.splitlines() if l.strip() and "%" not in l]
    if exit_code not in (None, 0):
        return f"{label} finished with code {exit_code}." + (f" It said: {lines[-1]}" if lines else "")
    return f"{label} finished." + (f" It said: {lines[-1]}" if lines else "")


# ---------------------------------------------------------------- admin launch

class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                ("hIconOrMonitor", wt.HANDLE), ("hProcess", wt.HANDLE)]


class Declined(Exception):
    pass


def launch(exe, params, cwd, admin=True):
    """Start a program (asking for admin rights if needed) and return its process handle."""
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x40  # SEE_MASK_NOCLOSEPROCESS: give us the process handle
    info.lpVerb = "runas" if admin else "open"
    info.lpFile, info.lpParameters, info.lpDirectory, info.nShow = exe, params, str(cwd), 1
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        if ctypes.GetLastError() == 1223:  # ERROR_CANCELLED: the admin prompt was declined
            raise Declined()
        raise ctypes.WinError()
    return info.hProcess


def still_running(handle):
    return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT


# ---------------------------------------------------------------- the runner

class Diagnostics:
    def __init__(self, announce, task, log=print):
        self.announce, self.task, self.log = announce, task, log
        self.current = None  # {"kind", "steps", "step", "percent"}
        self._lock = threading.Lock()

    def status(self):
        c = self.current
        if not c:
            return None
        label = STEPS[c["step"]]["label"] if c.get("step") else "starting"
        pct = f"{c['percent']:.0f} percent through the " if c.get("percent") is not None else "on the "
        return f"{KIND_NAMES[c['kind']]} are running: {pct}{label}."

    def start(self, kind, fake=False):
        """Start a scan. Returns what to say now. fake=True runs a harmless simulation (for tests)."""
        kind = kind.lower()
        if kind not in KINDS:
            return f"Error: unknown diagnostics '{kind}'. Use light, deep, sfc, dism or disk."
        with self._lock:
            if self.current:
                return self.status()
            steps = KINDS[kind]
            run_dir = RUNS_DIR / datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            run_dir.mkdir(parents=True, exist_ok=True)
            plan_steps = []
            for s in steps:
                spec = dict(STEPS[s], id=s)
                if fake:
                    spec.update(exe="powershell.exe", args=_fake_args(s))
                plan_steps.append(spec)
            (run_dir / "plan.json").write_text(json.dumps({"title": KIND_NAMES[kind], "steps": plan_steps}),
                                               encoding="utf-8")
            (run_dir / "run.ps1").write_text(RUNNER, encoding="utf-8-sig")
            params = f'-NoProfile -ExecutionPolicy Bypass -File "{run_dir / "run.ps1"}" -Dir "{run_dir}"'
            try:
                handle = launch("powershell.exe", params, run_dir, admin=not fake)
            except Declined:
                shutil.rmtree(run_dir, ignore_errors=True)
                return "Error: the admin prompt was declined, so the diagnostics didn't run."
            self.current = {"kind": kind, "steps": steps, "step": steps[0], "percent": None}
        threading.Thread(target=self._watch, args=(kind, steps, run_dir, handle), daemon=True).start()
        self._prune()
        what = " and ".join(STEPS[s]["label"] for s in steps)
        slow = " This can take a while." if "dism" in steps or "chkdsk" in steps else ""
        return f"Running {KIND_NAMES[kind].lower()}: {what}. Approve the admin prompt, and I'll report back.{slow}"

    def _watch(self, kind, steps, run_dir, handle):
        task_id, label = f"diag-{run_dir.name}", KIND_NAMES[kind]
        results, deadline = {}, time.time() + 4 * 3600
        try:
            while time.time() < deadline:
                alive = still_running(handle)
                for i, step in enumerate(steps):
                    if step in results:
                        continue
                    text = read_log(run_dir / f"{step}.log")
                    exit_file = run_dir / f"{step}.exit"
                    if exit_file.exists():
                        code = exit_file.read_text(encoding="utf-8", errors="replace").strip()
                        results[step] = summarize(step, text, int(code) if code.lstrip("-").isdigit() else None)
                        continue
                    pct = last_percent(step, text)
                    self.current.update(step=step, percent=pct)
                    overall = (i * 100 + (pct or 0)) / len(steps)
                    self.task(task_id, f"{label}: {STEPS[step]['label']}", overall)
                    break
                if (run_dir / "done").exists() or len(results) == len(steps) or not alive:
                    break
                time.sleep(1.5)
            if len(results) < len(steps):
                missing = [STEPS[s]["label"] for s in steps if s not in results]
                results["_"] = (f"The diagnostics window closed before {' and '.join(missing)} finished, "
                                "so I don't have a result for that.")
            report = " ".join(results[s] for s in steps if s in results)
            if "_" in results:
                report = (report + " " + results["_"]).strip()
            (run_dir / "report.txt").write_text(report, encoding="utf-8")
            self.announce(f"{label} complete. {report}")
        except Exception as e:
            self.log(f"[diagnostics] {e}")
            self.announce(f"Something went wrong while following the diagnostics: {e}")
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
            self.task(task_id, label, 100, done=True)
            self.current = None

    def _prune(self):
        runs = sorted(p for p in RUNS_DIR.iterdir() if p.is_dir())
        for old in runs[:-KEEP_RUNS]:
            shutil.rmtree(old, ignore_errors=True)


def _fake_args(step):
    """A harmless stand-in that prints output shaped like the real tool's (used by the tests)."""
    lines = {"sfc": ("'Verification ' + $n + '% complete.'", "Windows Resource Protection did not find any integrity violations."),
             "dism": ("'[=====   ' + $n + '.0%   ]'", "The restore operation completed successfully."),
             "chkdsk": ("'Progress: 1 of 9 done; Stage: 50%; Total: ' + $n + '%; ETA: 0:00:01'",
                        "Windows has scanned the file system and found no problems.")}[step]
    script = (f"foreach ($n in 0,20,40,60,80,100) {{ Write-Output ({lines[0]}); Start-Sleep -Milliseconds 400 }}; "
              f"Write-Output '{lines[1]}'")
    return f'-NoProfile -Command "{script}"'


# ---------------------------------------------------------------- network (no admin needed)

def wifi_info():
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=10,
                             creationflags=CREATE_NO_WINDOW).stdout.decode("mbcs", errors="replace")
    except Exception:
        return None
    ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
    signal = re.search(r"^\s*Signal\s*:\s*(\d+)%", out, re.M)
    if not ssid:
        return None
    return ssid.group(1).strip(), int(signal.group(1)) if signal else None


def network_check():
    """A quick, speakable network report. Flushes the DNS cache if name lookups fail."""
    parts = []
    ip, wifi = local_ip(), wifi_info()
    if not ip:
        return "You're not connected to any network."
    if wifi:
        name, signal = wifi
        parts.append(f"You're on the Wi-Fi network {name}" + (f" at {signal} percent signal." if signal else "."))
    else:
        parts.append("You're connected by cable or another adapter.")
    pings = [p for p in (online() for _ in range(3)) if p is not None]
    if not pings:
        return " ".join(parts) + " But the internet isn't reachable: check the router or your connection."
    parts.append(f"Internet latency is about {round(sum(pings) / len(pings))} milliseconds.")

    def dns_ok():
        try:
            socket.gethostbyname("www.microsoft.com")
            return True
        except OSError:
            return False
    if dns_ok():
        parts.append("Name lookups work. Everything looks healthy.")
    else:
        subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=15, creationflags=CREATE_NO_WINDOW)
        parts.append("Name lookups were failing, so I flushed the DNS cache: "
                     + ("that fixed it." if dns_ok() else "still failing. Try restarting the router."))
    return " ".join(parts)
