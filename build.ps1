$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = ".\.venv\Scripts\python.exe"
& $python -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
& $python -m PyInstaller --noconfirm --onefile --windowed --distpath "dist/preview" --name InFalsus-AutoCraft --add-data "craft/data.json:craft" main.py
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
