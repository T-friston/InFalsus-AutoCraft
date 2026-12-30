# 第三方组件

[in falsus拼豆小助手](https://github.com/T-friston/InFalsus-AutoCraft) 的原创代码使用 [MIT 许可](../LICENSE)。游戏名称、卡牌名称及游戏内容归原权利人所有。

Windows 文件夹版使用以下项目。解压后可在 `docs/licenses` 查看随包提供的许可文本。

| 组件 | 项目和源码 | 包内说明 |
| --- | --- | --- |
| Python | [CPython](https://github.com/python/cpython) | Python.txt |
| NumPy | [NumPy](https://github.com/numpy/numpy) | numpy |
| HiGHS 求解器 | [HiGHS / highspy](https://github.com/ERGO-Code/HiGHS) | highspy |
| Pillow | [Pillow](https://github.com/python-pillow/Pillow) | pillow |
| PyInstaller | [PyInstaller](https://github.com/pyinstaller/pyinstaller) | pyinstaller |
| Qt、PySide6、Shiboken6 | [Qt 6.11.3 源码](https://download.qt.io/archive/qt/6.11/6.11.3/submodules/) · [Qt for Python 源码](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.11.3) | [LGPL v3](licenses/LGPL-3.0-only.txt) 和 [GPL v3](licenses/GPL-3.0-only.txt) |

发行包动态加载未修改的 Qt 及其 Python 绑定。相应库文件放在 `_internal` 下，可用兼容版本替换。允许为调试这些库的修改而进行逆向工程。
