$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = ".\.venv\Scripts\python.exe"
& $python -c "import platform,sys;sys.exit(0 if sys.platform=='win32' and platform.machine().lower() in ('amd64','x86_64') and sys.maxsize>2**32 else 1)"
if ($LASTEXITCODE -ne 0) { throw "Use Windows x64 Python" }
& $python -X utf8 -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
# Build in a new directory to avoid replacing an open copy or user files.
$stage = Join-Path "dist" ("stage-" + [guid]::NewGuid().ToString("N"))
$versionFile = Join-Path $stage "version.txt"
& $python -X utf8 -m tools.windows_version $versionFile
if ($LASTEXITCODE -ne 0) { throw "Version metadata failed" }
& $python -X utf8 -m PyInstaller --version-file $versionFile --add-binary ".venv/Lib/site-packages/highspy.libs/*.dll:highspy.libs" --onedir --windowed --noupx --distpath $stage --workpath "build/portable" --name InFalsus-AutoCraft --add-data "craft/data.json:craft" main.py
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
& $python -X utf8 tools/package_windows.py $stage
if ($LASTEXITCODE -ne 0) { throw "Packaging failed" }
