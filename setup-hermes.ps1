# Optional: set up Hermes Agent as Jarvis's helper for long, many-step jobs.
# Installs Hermes (the light way: no web browser, no mouse-and-keyboard control), makes a long-memory
# copy of Jarvis's chat model for it, and points Hermes at your local Ollama. Nothing goes online
# except the downloads. Run it again any time; it skips what's already done.
#   powershell -ExecutionPolicy Bypass -File setup-hermes.ps1   (the one-line installer offers it too)

Set-Location $PSScriptRoot
Write-Host "== Hermes Agent (Jarvis's helper) ==" -ForegroundColor Cyan

function Find-Hermes {
    $cmd = Get-Command hermes -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $exe = Join-Path $env:LOCALAPPDATA "hermes\bin\hermes.exe"
    if (Test-Path $exe) { return $exe }
    return $null
}

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host "Ollama isn't installed. Run setup.bat (or the one-line installer) first." -ForegroundColor Red
    exit 1
}

# 1. Hermes itself (about 1 GB: it brings its own Python, Node.js and tools, kept apart from Jarvis)
$hermes = Find-Hermes
if ($hermes) {
    Write-Host "Hermes: already installed"
} else {
    Write-Host "Installing Hermes Agent from Nous Research (about 1 GB, a few minutes)..."
    $installer = Invoke-RestMethod "https://hermes-agent.nousresearch.com/install.ps1"
    & ([scriptblock]::Create($installer)) -NonInteractive -SkipBrowser -SkipComputerUse
    $hermes = Find-Hermes
    if (-not $hermes) { Write-Host "Hermes didn't install. Scroll up for the error, then run this again." -ForegroundColor Red; exit 1 }
}

# 2. A long-memory copy of the chat model (Hermes needs 64,000 tokens; nothing is downloaded)
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$chat = "gemma4:e4b"
if (Test-Path $venvPython) {
    $fromSettings = (& $venvPython -c "from jarvis.config import load_config; print(load_config()['llm_model'])" 2>$null)
    if ($fromSettings) { $chat = "$fromSettings".Trim() }
}
$long = ($chat -replace "[:/]", "-") + "-64k"
$modelfile = Join-Path $env:TEMP "jarvis-hermes.Modelfile"
"FROM $chat`nPARAMETER num_ctx 65536" | Set-Content -Encoding ascii $modelfile
Write-Host "Making $long (a long-memory copy of $chat)..."
& ollama create $long -f $modelfile *> $null
Remove-Item $modelfile -ErrorAction SilentlyContinue
if ($LASTEXITCODE -ne 0) { Write-Host "Couldn't make $long. Is $chat installed? Run setup.bat first." -ForegroundColor Red; exit 1 }

# 3. Point Hermes at it: the main brain, and for pictures too (gemma4 can see images).
#    Session naming is off: it's an extra AI call on every job that only names the session.
$settings = @(
    @("model.provider", "custom"),
    @("model.base_url", "http://localhost:11434/v1"),
    @("model.default", $long),
    @("auxiliary.vision.provider", "main"),
    @("auxiliary.vision.model", $long),
    @("auxiliary.title_generation.enabled", "false")
)
foreach ($s in $settings) {
    & $hermes config set $s[0] $s[1] | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Host "Couldn't set $($s[0]) in Hermes's settings." -ForegroundColor Yellow }
}

Write-Host ""
Write-Host "Hermes is ready, using $long. Jarvis hands it long jobs (it asks you first)." -ForegroundColor Green
Write-Host "Optional: install Claude Code and sign in once, and Jarvis can offer Claude when Hermes can't do a job."
