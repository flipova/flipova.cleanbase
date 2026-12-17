# Usage : .\scripts\build.ps1 [windows|apk|aab]
param([string]$Target = "windows")
Set-Location (Join-Path $PSScriptRoot "..")
python -m pip install -q "flet==1.1.3" "flet-cli==1.1.3"
flet build $Target --yes
Write-Host "Résultat dans build\$Target"
