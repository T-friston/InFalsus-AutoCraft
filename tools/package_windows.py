"""将 PyInstaller 的目录版和玩家使用说明放入同一个 zip。"""

import hashlib
import shutil
import subprocess
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "InFalsus-AutoCraft"
FILENAME = NAME + "-Windows-x64.zip"


def package(stage):
    app = stage.resolve() / NAME
    if not app.is_relative_to(ROOT / "dist") or not (app / "_internal").is_dir():
        raise ValueError("请使用 build.ps1 创建新的目录版")
    executable = app / (NAME + ".exe")
    subprocess.run([executable, "--self-test"], cwd=app, check=True, timeout=90)

    for filename in (
        "README.md",
        "LICENSE",
        "docs/guide.md",
        "docs/preview.png",
        "docs/solver.png",
        "docs/share.png",
        "docs/drops.png",
        "docs/battle.png",
        "docs/workshop.png",
        "docs/suggest.png",
        "docs/goal.png",
        "docs/hint.png",
        "docs/third-party.md",
        "docs/licenses/LGPL-3.0-only.txt",
        "docs/licenses/GPL-3.0-only.txt",
    ):
        destination = app / filename
        destination.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / filename, destination)
    notices = app / "docs/licenses"
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python.txt")
    for dep in ("pillow", "numpy", "pyinstaller", "highspy"):
        pkg = distribution(dep)
        for f in pkg.files or ():
            if ".dist-info/licenses/" in str(f):
                out = notices / dep / Path(*f.parts[2:])
                out.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(pkg.locate_file(f), out)
    shutil.copyfile(ROOT / "docs/start.txt", app / "先看这里.txt")

    archive = ROOT / "dist" / FILENAME
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(app.rglob("*")):
            if path.is_file():
                if path.suffix.lower() in {".sav", ".log"} or ".local." in path.name:
                    raise ValueError("打包目录中有本地文件")
                out.write(path, path.relative_to(app.parent))
    with zipfile.ZipFile(archive) as z:
        if z.testzip() or NAME + "/_internal/craft/data.json" not in z.namelist():
            raise ValueError("压缩包不完整")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (archive.parent / "SHA256SUMS.txt").write_text(
        f"{digest}  {archive.name}\n", encoding="ascii"
    )
    print(archive, digest)


if __name__ == "__main__":
    package(Path(sys.argv[1]))
