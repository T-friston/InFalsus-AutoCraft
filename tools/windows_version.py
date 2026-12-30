"""从程序自身的名称与版本生成 Windows 文件属性。"""

import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

from craft import APP_NAME, __version__


def write_version(path):
    major, minor, patch = __version__.split(".")
    numbers = (int(major), int(minor), int(patch), 0)
    fields = {
        "CompanyName": "T-friston",
        "FileDescription": APP_NAME,
        "ProductName": APP_NAME,
        "OriginalFilename": "InFalsus-AutoCraft.exe",
        "FileVersion": __version__,
        "ProductVersion": __version__,
    }
    strings = [StringStruct(k, v) for k, v in fields.items()]
    info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=numbers, prodvers=numbers, fileType=1, OS=0x40004, flags=0
        ),
        kids=[
            StringFileInfo([StringTable("080404b0", strings)]),
            VarFileInfo([VarStruct("Translation", [0x0804, 1200])]),
        ],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(info), encoding="utf8")


if __name__ == "__main__":
    write_version(Path(sys.argv[1]))
