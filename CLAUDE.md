# Jarvis: notes for Claude

Claude Code reads this file at the start of every chat in this folder. **Read `HANDOFF.md` next**: it says
where the work stands and what's left. Before you end a session (or when the user asks), update
`HANDOFF.md`: what changed, what's half done, what's next. Keep both files free of personal details.

## What this is

A free, private voice assistant for Windows (Python 3.11, local AI through Ollama). The window is a
pywebview app (`jarvis/gui.py` + `jarvis/ui/index.html`); holograms open in `jarvis/ui/holo.html`
(three.js). See `README.md` for features and settings.

## Working rules (the user's standing instructions)

- Commit or push only when asked. Work on a branch, not `main`; PRs go to `main`.
- Commit as: `git -c user.name=sashaironfist -c user.email=97107514+sashaironfist@users.noreply.github.com commit`
  (there's no local git identity). Commit messages end with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; PR bodies end with
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Never upload or commit `profile/` (voice data, settings, logs, the user's icon), `models/`, `jarvis.log`.
- Downloads (models, packages) need the user's OK first, naming the source and size.
- Don't change Windows/system settings without asking; never approve UAC or permission prompts.
- Don't imitate a real actor's voice.
- Write for a non-programmer: plain words, short.

## How to work on it

- Tests: `.venv\Scripts\python.exe -m unittest` (standard library only, in `tests/`). GitHub Actions
  runs them on Windows for every PR (`.github/workflows/tests.yml`).
- Holograms: `jarvis/hologram.py` (prompt, schema, Ollama streaming) and `jarvis/assembly.py` (turns
  "attached to X at side Y" into positions, plus repairs for common small-model mistakes). To try
  designs without the app, generate with `stream_model(cfg, design_prompt("a thing"), print)` and
  view them in `holo.html` with `showSpec(spec)`; delete any sample JSON before committing.
- Installing: `install.ps1` (the README's one-line `irm ... | iex` install; never `exit` in it) then
  `setup.ps1` (packages, models, shortcut). Keep the README's install line and the script in step.
- Helper agents: `agents.py` + the `hand_off` tool: Hermes Agent (`hermes -z`, local) first, then
  Claude Code (`claude -p`, online, always asks). Tests never start either program.
  `setup-hermes.ps1` installs and configures Hermes (optional; `install.ps1` offers it).
- Other modules: `updates.py` (GitHub update check), `backup.py` (export/import `profile/`),
  `slash.py` (/commands; every one must be in the README), `tools.py` (what the AI can do,
  including `run_command` / `open_terminal`). Tests never touch the network or run real commands.
- Bash heredocs on this machine halve backslashes: use the Edit tool for code with `\` line
  continuations or `\n`.
