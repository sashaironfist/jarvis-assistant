# Handoff: where the work stands

Update this at the end of every session. Newest first.

## Status right now (end of 2026-12-07)

- **PR #5** (`feature/jarvis-upgrades`) is merged into `main`, with the drag-and-drop fix below, and
  its branch is deleted. The one-line installer (part 4) and the helper agents (part 5) are merged
  too, their branches deleted.
- Old merged branches `feature/tests` and `feature/better-holograms` are still on GitHub (the user
  asked to delete only `feature/jarvis-upgrades`).
- The Desktop folder `jarvis-assistant-feature-jarvis-upgrades` began as an unzipped download; it is now
  a real git checkout. Its `.venv`, `models/` and `profile/` stay out of git (.gitignore).
  Its `profile/` is fresh (no setup zip was imported).
- Moving to another PC:
  1. In PowerShell: `irm https://raw.githubusercontent.com/sashaironfist/jarvis-assistant/main/install.ps1 | iex`
     (installs Git/Python/Ollama if missing, clones to `%USERPROFILE%\Jarvis`, runs setup; say yes
     to the hologram model, and to Hermes at the end if wanted). That replaces the old clone +
     `setup.bat` steps.
  2. Copy the `Jarvis-setup-*.zip` from the old PC's Desktop, then
     `start.bat --import-setup "path\to\Jarvis-setup-....zip"` (settings, voice training, memory).
  3. For the Claude backup: install Claude Code, run `claude` once and sign in.
  4. Open Claude Code in the folder: it reads `CLAUDE.md`, then this file.
- Next up: the user signs in to `claude` (expired here), then try a handoff from the real window; try the install line on a PC (or a fresh Windows user) without Git/Python/Ollama; check the 📎 dialog in the real
  window (drag-and-drop works).

## Latest session, part 5 (2026-12-07, late): helper agents, Hermes then Claude

- The user asked: install Hermes Agent the light way, and have Jarvis use it (with gemma), falling back
  to Claude Code when Hermes can't do a job.
- **Hermes installed** on this PC with the official `install.ps1 -NonInteractive -SkipBrowser
  -SkipComputerUse` (no Chromium, no computer-use driver). Lives in `%LOCALAPPDATA%\hermes`.
- **`gemma4-e4b-64k`**: an Ollama copy of gemma4:e4b with `num_ctx 65536` (Hermes wants 64K).
- **Jarvis side**: `jarvis/agents.py` (find the programs, `ask_hermes` = `hermes -z`, `ask_claude` =
  `claude -p --output-format text`, `gave_up` spots "I couldn't..." answers) and the `hand_off` tool in
  `tools.py`: asks, runs Hermes (15 min max), and if it fails or gives up, asks again before Claude
  (10 min max; the question says the job goes to Anthropic). Settings `helper_agent`, `hermes_model`,
  `claude_fallback`. README section "Helper agents (optional)". `tests/test_agents.py`. 230 tests pass.
- Hermes v0.23.6 is set up with `hermes config set model.provider custom` / `model.base_url
  http://localhost:11434/v1` / `model.default gemma4-e4b-64k` (the README's steps, checked). Its
  telemetry is off by default.
- **Real tests on this laptop:** a one-line sum took 4 min 21 s cold (Hermes's long system prompt on
  CPU), then 22 s warm. Through `hand_off`, "count the .py files in jarvis\ and name the 3 biggest" took
  5 min 49 s: the 3 biggest were right, but it said 10 files (there are 23) and reported success, so
  the Claude fallback can't catch confidently wrong answers, only failures and "I couldn't".
- The Claude step was tried directly: the `claude` CLI here (npm, `%APPDATA%\npm`) has an expired
  login (401). The user must run `claude` once and sign in; Jarvis reported the error cleanly.
- **qwen3-coder tried as Hermes's brain** (`qwen3-coder-64k`, 25 GB loaded): same job took 14 min 58 s
  (2 s under the limit), right count but wrong third file. Not worth it on this CPU; Hermes is back on
  `gemma4-e4b-64k` (the `qwen3-coder-64k` copy is still in Ollama, costing no extra disk).
- Hermes settings now also: `auxiliary.vision` = main / `gemma4-e4b-64k` (pictures stay local),
  `auxiliary.title_generation.enabled` = false (one less AI call per job). Only one big model fits
  in 31 GB at a time, so no other side models were connected. Hermes's own Claude option needs a paid
  Anthropic API key, so the Claude backup stays in Jarvis (`claude -p`).
- **`setup-hermes.ps1`** does all of the above on any PC (install light, 64K copy of `llm_model`,
  config); re-runnable. `install.ps1` offers it at the end (default no). README: "Helper agents"
  uses it, with real timings; "Move Jarvis to another PC" is now the full recipe. 231 tests pass.
- Not done: trying it by voice/chat in the real window; the user's sign-in to Claude Code.

## Latest session, part 4 (2026-12-07, night): one-line installer

- **`install.ps1`** at the repo root, run with `irm .../main/install.ps1 | iex`. It asks, then installs
  missing Git / Python 3.12 / Ollama with winget (ids `Git.Git`, `Python.Python.3.12`,
  `Ollama.Ollama`), clones (depth 1) into `$HOME\Jarvis` or `$env:JARVIS_DIR`, or `git pull`s an
  existing copy, waits for Ollama, then runs `setup.ps1`. It runs inside the user's own window, so it
  must never use `exit` (it `return`s from `Install-Jarvis`; a test checks this).
  `$env:JARVIS_SKIP_SETUP = "1"` stops after the download (used for testing).
- README "Setup" now starts with "Quick install (one line)"; the old steps are "Install by hand".
  `tests/test_install.py`: README and script agree, no `exit`, both .ps1 files parse. 220 tests pass.
- Tested: fresh download, second run updates, refuses a folder that isn't Jarvis. **Not tested:** the
  winget path (this PC already has Git, Python and Ollama). The line from GitHub itself works
  (checked after merging, with setup skipped).
- npm was considered and rejected: Jarvis is Python, not JavaScript.

## Latest session, part 3 (2026-12-07, evening): drag-and-drop fix, pypdf (on `main`)

- **Drag-and-drop was broken for files over 50 MB**: pywebview 6.2.1 only puts `pywebviewFullPath` on the
  event a *Python-side* drop listener gets, never on the page's own File objects, so every drop went the
  base64 route. Fix: `Gui._listen_for_drops` / `_on_drop` in `gui.py` tell the page where each file is
  (`window.jarvisDropPaths`), and the page's drop handler waits up to 2 s for that, then falls back to
  base64. Tests in `tests/test_ui.py` (`DroppedFiles`). 217 tests pass. Hand-tested in the real window:
  a small PDF and a 64 MB log dragged from Explorer both attached straight from disk (no base64 copy).
  The 📎 dialog hasn't been confirmed separately.
- **pypdf 7.3.0 installed** in `.venv` (user OK'd). Checked: a two-page PDF reads page by page. Still
  optional, not in `requirements.txt`.

## Latest session, part 2 (2026-12-07): smarter, file uploads, updating section (in PR #5)

Version 0.3.0. 215 tests pass. Checked with the real AI (memory, pictures, Word, a big log, audio, CSV, sarcasm).

- **Smarter** (`brain.py`): better instructions (work out what's meant, do every step, ask when a
  wrong guess matters, don't make things up); each message carries the title of the window the user
  is in (`pc.working_window`, setting `notice_active_window`); `look_at_screen` tool (screenshot via
  pywin32 GDI + PyAV JPEG in `pc.screen_jpeg`, sent to the vision model, never saved; a PowerShell
  version was blocked by Defender, so don't go back to that); effort "thorough" = thinking on
  (gemma4 thinking: ~21 s and correct in tests; qwen3.5:9b thinking was ~58 s, so `smart_model` is
  empty by default and optional); MAX_TOOL_ROUNDS 8. Tables (CSV/XLSX) get exact "quick facts"
  (`attachments.table_facts`) because the small model fumbles sums. "remember that …" is an
  instant phrase (commands.py) because the AI sometimes only *said* it saved things.
- **Memory** (`jarvis/memory.py`, `profile/memory.json`): `remember_fact` (with optional `replaces`)
  / `forget_fact` tools, facts go in the system prompt, `/memory`, list with ✕ in Settings → Smarts.
- **Attaching files** (`jarvis/attachments.py`): text/code/web/email/notebook, docx/pptx/xlsx/odf/
  epub/rtf, PDF (pypdf if installed, else a simple built-in reader), pictures (PyAV → JPEG for the
  vision model), audio (Whisper), video (4 frames + transcript), zip listing. Long files: the start
  goes in the message, `read_file` searches the rest; after the turn the file shrinks to a note in
  history. Window: 📎 button (native dialog, paths), drag-and-drop and paste (base64, ≤50 MB) in
  `index.html` "attaching files"; Bridge `pick_files` / `attach_path` / `attach_data`.
- **Updating Jarvis**: README section, Settings section "Updating Jarvis" (version, toggle, check,
  Update now, how-to), and `/update [now]`.
- Not tried in the real app window yet: the native file dialog, the Smarts settings. (Drag-drop from
  Explorer didn't give `pywebviewFullPath` to the page: fixed in part 3.)

## Latest session, part 1 (2026-12-07): the user's 10-item list (in PR #5)

190 tests pass. Version bumped to 0.2.0.

1. **Export/import setup**: `export-setup.bat` / `start.bat --export-setup` zips `profile/` (minus
   diagnostics) to the Desktop; `--import-setup ZIP` restores it, keeping the old profile.
   `jarvis/backup.py`, `tests/test_backup.py`. README section "Move Jarvis to another PC".
2. **This file + `CLAUDE.md`.**
3. **Hologram build progress**: `stream_model(..., on_progress=)` reports loading/planning/building
   with the partial plan; `holo.html` shows a "Fabrication log" panel (steps, plan, last parts,
   timer, meter).
4. **Loop-de-loops**: prompt rule for curves; `assembly.py` turns "loop"/"hoop" parts into upright
   tori and lays down "track"/"rail" boxes that stand on end (posts/supports are left alone).
   Checked with a generated roller coaster and theme park: loops come out as upright rings.
5. **Update notices**: `jarvis/updates.py` checks GitHub (version in `__init__.py`, then newest
   commit date) on each start unless `update_notice` is off. Card in the window: Update now
   (`git pull --ff-only`, only on a clean `main` checkout) / Not now / Don't tell me again.
   Settings → About has the toggle and "Check for updates now". `tests/test_updates.py`.
6. **Right-click menu** (`index.html`, "right-click menu" section): copy/paste/cut/select all in
   fields, copy message, ask again, read aloud, ask about selected text, Answer effort
   (quick/normal/thorough), talk, mic, chat, new conversation, projector, settings. New setting
   `effort` (also `/effort`, and a select in Settings → Commands). In `brain.py`, `EFFORT_LINES`
   changes the length rule; "thorough" also sends `think: true` to thinking models.
7. **Terminal**: `run_command` takes multi-line scripts, an optional `folder` and `minutes`
   (max 10); new `open_terminal` tool opens a visible PowerShell window (asks if it runs a command);
   `/ps [command]` (aliases /terminal /cmd /powershell). Output shows in the chat as a terminal block.
8. **Irony**: a tone/sarcasm rule in the system prompt (never act on sarcastic orders).
9. **Protocols**: focus, good morning, health check, movie night, silent running, back to work
   (in `config.py` DEFAULTS and `config.json`). New step option `"report": true` speaks a tool's result.
10. **Animations**: messages slide in, "thinking" dots in the chat, status text fades, a ring pulses
    when listening starts, boot fade-in, settings sections stagger in, buttons press, menu pops.
    All turned off for people who ask Windows for reduced motion.

## Next

- Not tried in the real app yet (only in the browser demo and tests): the update card on a real
  start, the right-click clipboard through pywebview, `/ps`, and `open_terminal`. Worth a quick run.
- Thin angled hologram parts (bicycles) are still weak; the AI rarely uses `tilt`.

## Done before

- **PR #1** (merged): the Jarvis window, voice training, instant and slash commands, holograms.
- **PR #2** (merged): unit tests + GitHub Actions on Windows.
- **PR #3** (merged): holograms rebuilt. The AI (`hologram_model`, default `qwen3.5:9b`, falls back to
  `llm_model`) writes a plan, then parts attached to each other; `jarvis/assembly.py` places them and
  repairs common mistakes. Setup offers to download the hologram model.
- **PR #5** (merged 2026-12-07): the three sessions above (version 0.3.0).

## Notes for whoever continues

- Generating one hologram with qwen3.5:9b takes about 2 to 4 minutes on this CPU.
- To try the window without the app: serve `jarvis/ui` (e.g. `python -m http.server 8765` there) and
  open it in a browser; it runs in demo mode. The browser caches hard: add `?v=N` to reload.
- Remote branches `feature/tests` and `feature/better-holograms` are merged but weren't deleted
  (deleting was blocked); the user can delete them.
