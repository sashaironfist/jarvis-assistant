# Jarvis one-line installer. Paste this into PowerShell:
#
#   irm https://raw.githubusercontent.com/sashaironfist/jarvis-assistant/main/install.ps1 | iex
#
# It installs what's missing (Git, Python 3.12, Ollama; it asks first, using Windows' own winget),
# downloads Jarvis into %USERPROFILE%\Jarvis (or $env:JARVIS_DIR), then runs setup.ps1.
# Run it again any time: it updates an existing copy instead of downloading a new one.
# For testing: $env:JARVIS_SKIP_SETUP = "1" stops after the download.

function Install-Jarvis {
    $repo = "https://github.com/sashaironfist/jarvis-assistant.git"
    $folder = if ($env:JARVIS_DIR) { $env:JARVIS_DIR } else { Join-Path $HOME "Jarvis" }

    Write-Host "== Installing Jarvis ==" -ForegroundColor Cyan
    Write-Host "Folder: $folder"

    function Update-Path {
        # Programs winget just installed aren't on this window's PATH yet
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User")
    }

    function Test-Python {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            foreach ($v in "3.11", "3.12", "3.13", "3.10") {
                & py "-$v" -c "pass" 2>$null
                if ($LASTEXITCODE -eq 0) { return $true }
            }
        }
        if (Get-Command python -ErrorAction SilentlyContinue) {
            $ver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($ver -in "3.10", "3.11", "3.12", "3.13") { return $true }
        }
        return $false
    }

    # What's missing: name, winget id, how to check, where to get it by hand
    $needs = @(
        @{ Name = "Git";         Id = "Git.Git";            Have = { [bool](Get-Command git -ErrorAction SilentlyContinue) }; Url = "https://git-scm.com/download/win" },
        @{ Name = "Python 3.12"; Id = "Python.Python.3.12"; Have = { Test-Python };                                           Url = "https://www.python.org/downloads/" },
        @{ Name = "Ollama";      Id = "Ollama.Ollama";      Have = { [bool](Get-Command ollama -ErrorAction SilentlyContinue) }; Url = "https://ollama.com" }
    )
    $missing = @($needs | Where-Object { -not (& $_.Have) })

    if ($missing.Count -gt 0) {
        $names = ($missing | ForEach-Object { $_.Name }) -join ", "
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            Write-Host "Jarvis needs: $names. Install them from:" -ForegroundColor Yellow
            $missing | ForEach-Object { Write-Host "  $($_.Name): $($_.Url)" }
            Write-Host "Then paste the install line again."
            return
        }
        Write-Host ""
        Write-Host "Jarvis needs $names, which this PC doesn't have yet." -ForegroundColor Yellow
        $answer = Read-Host "Install them now with winget (free, from their official publishers)? (Y/n)"
        if ($answer -match '^\s*n') {
            Write-Host "OK. Install them yourself, then paste the install line again:"
            $missing | ForEach-Object { Write-Host "  $($_.Name): $($_.Url)" }
            return
        }
        foreach ($m in $missing) {
            Write-Host "Installing $($m.Name)..."
            winget install --id $m.Id --exact --source winget
            if ($LASTEXITCODE -ne 0) {
                Write-Host "Couldn't install $($m.Name). Get it from $($m.Url), then paste the install line again." -ForegroundColor Red
                return
            }
        }
        Update-Path
    }

    # Download Jarvis, or update the copy that's already there
    if (Test-Path (Join-Path $folder ".git")) {
        Write-Host "Jarvis is already in $folder. Updating it..."
        git -C $folder pull --ff-only
        if ($LASTEXITCODE -ne 0) { Write-Host "Couldn't update (files changed by hand?). Carrying on with what's there." -ForegroundColor Yellow }
    } elseif ((Test-Path $folder) -and (Get-ChildItem $folder -Force | Select-Object -First 1)) {
        Write-Host "$folder already exists and isn't a Jarvis download. Move it, or pick another folder:" -ForegroundColor Red
        Write-Host '  $env:JARVIS_DIR = "C:\Jarvis"   (then paste the install line again)'
        return
    } else {
        Write-Host "Downloading Jarvis..."
        git clone --depth 1 $repo $folder
        if ($LASTEXITCODE -ne 0) { Write-Host "Download failed. Are you online?" -ForegroundColor Red; return }
    }

    if ($env:JARVIS_SKIP_SETUP) { Write-Host "Downloaded (setup skipped)."; return }

    # Ollama needs a moment to start after it's first installed
    foreach ($i in 1..15) {
        & ollama list *> $null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 2
    }

    # The rest (Python packages, speech and AI models, desktop shortcut) is the normal setup
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $folder "setup.ps1")
    if ($LASTEXITCODE -ne 0) { return }

    # Optional extra: the Hermes helper agent for long jobs (see "Helper agents" in the README)
    Write-Host ""
    Write-Host "Optional: Hermes Agent, a helper for long, many-step jobs (about 1 GB more; slow on laptops)."
    $answer = Read-Host "Set it up too? (y/N)"
    if ($answer -match '^\s*y') {
        powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $folder "setup-hermes.ps1")
    } else {
        Write-Host "Skipped. Add it any time: run setup-hermes.ps1 in the Jarvis folder."
    }
}

Install-Jarvis
