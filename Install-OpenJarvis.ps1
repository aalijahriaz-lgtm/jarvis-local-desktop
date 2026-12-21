$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$uri = 'https://open-jarvis.github.io/OpenJarvis/install.ps1'
$destination = Join-Path $PSScriptRoot 'openjarvis-official-installer.ps1'
Write-Host 'Downloading the official OpenJarvis installer for review.'
Invoke-WebRequest -UseBasicParsing -Uri $uri -OutFile $destination -ErrorAction Stop
Write-Host "Installer saved at: $destination"
Start-Process notepad.exe -ArgumentList ('"' + $destination + '"')
Write-Host 'Review the downloaded script. It may download Git, Python, uv, Ollama, and models; it uses disk space and internet.'
$answer = Read-Host 'Type INSTALL after reviewing the official installer, or press Enter to stop'
if ($answer -cne 'INSTALL') { Write-Host 'Cancelled. No installer executed.'; exit 0 }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $destination
if ($LASTEXITCODE -ne 0) { throw "Official installer failed (exit $LASTEXITCODE). Review its terminal output." }
Write-Host 'OpenJarvis setup finished. Run jarvis doctor in a new PowerShell window.'
Write-Host 'Make sure Ollama is running. If needed, run: ollama pull qwen3.5:2b'
