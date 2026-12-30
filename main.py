import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QApplication

from craft.model import BOARDS, TASKS
from craft.workbench import Studio


def main():
    if "--self-test" in sys.argv:
        # 发行包自检只创建临时草稿，不接管游戏，也不读取当前玩家存档。
        app = QApplication(["InFalsus-AutoCraft", "-platform", "offscreen"])
        with TemporaryDirectory() as folder:
            win = Studio(Path(folder) / "test.json")
            win.show()
            app.processEvents()
            if win.stack.currentIndex() != 0:
                raise RuntimeError("启动页不匹配")
            if len(BOARDS) != 42 or len(TASKS) != 85 or win.list.count() != 85:
                raise RuntimeError("配方或精通数据不完整")
            for page in (0, 1, 2):
                win.tab(page)
                app.processEvents()
                if win.grab().isNull():
                    raise RuntimeError("无法绘制页面")
            win.close()
            app.processEvents()
        return
    app = QApplication([])
    win = Studio()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
