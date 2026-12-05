# Jarvis setup: makes a private Python environment (.venv), installs the Python
# packages, downloads the speech models, and checks that Ollama has the AI model.
# Run it with setup.bat (double-click), or:  powershell -ExecutionPolicy Bypass -File setup.ps1

Set-Location $PSScriptRoot
Write-Host "== Jarvis setup ==" -ForegroundColor Cyan

function Stop-Setup($message) {
    Write-Host $message -ForegroundColor Red
    exit 1
}

# Windows can't load some of the speech libraries from very deep folders.
if ($PSScriptRoot.Length -gt 150) {
    Stop-Setup ("This folder's path is too long for Windows ($($PSScriptRoot.Length) characters).`n" +
                "Move the Jarvis folder somewhere shorter, like C:\Jarvis or Documents\Jarvis, and run setup again.")
}

# 1. A Python version the speech packages support
function Find-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in "3.11", "3.12", "3.13", "3.10") {
            $exe = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
        }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $ver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($ver -in "3.10", "3.11", "3.12", "3.13") {
            return (& python -c "import sys; print(sys.executable)").Trim()
        }
    }
    return $null
}

$python = Find-Python
if (-not $python) {
    Stop-Setup "Python 3.10-3.13 not found. Install Python 3.12 from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run setup again."
}
Write-Host "Python: $python"

# 2. Virtual environment + packages
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating the virtual environment..."
    & $python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Stop-Setup "Couldn't create the virtual environment." }
}
Write-Host "Installing Python packages (a few minutes the first time)..."
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Stop-Setup "Package install failed. Scroll up for the error." }

# 3. Speech models
& $venvPython -m jarvis --download-models
if ($LASTEXITCODE -ne 0) { Stop-Setup "Model download failed. Scroll up for the error, then run setup again." }

# 4. Ollama and the AI model
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host ""
    Write-Host "Ollama isn't installed. It runs the AI brain, free and offline." -ForegroundColor Yellow
    Write-Host "Install it from https://ollama.com, then run setup again." -ForegroundColor Yellow
    exit 1
}
$model = (Get-Content config.json -Raw | ConvertFrom-Json).llm_model
if (-not $model) { $model = "gemma4:e4b" }
$installed = (& ollama list) -join "`n"
if ($installed -notmatch [regex]::Escape($model)) {
    Write-Host "Downloading the AI model $model (a few GB, one time)..."
    & ollama pull $model
    if ($LASTEXITCODE -ne 0) { Stop-Setup "Couldn't download $model." }
}

# 5. Desktop shortcut (optional)
Write-Host ""
$answer = Read-Host "Put a J.A.R.V.I.S. shortcut on your desktop? (Y/n)"
if ($answer -notmatch '^\s*n') {
    & $venvPython -m jarvis --make-shortcut
    if ($LASTEXITCODE -ne 0) { Write-Host "Couldn't make the shortcut. You can try later: start.bat --make-shortcut" -ForegroundColor Yellow }
} else {
    Write-Host "No shortcut. Make one any time with: start.bat --make-shortcut"
}

Write-Host ""
Write-Host "All set! Double-click start.bat (or the desktop shortcut): the Jarvis window opens. Say 'Hey Jarvis' or click the orb." -ForegroundColor Green
