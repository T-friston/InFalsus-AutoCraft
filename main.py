import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QApplication

from craft import APP_NAME, __version__
from craft.model import BOARDS, TASKS
from craft.workbench import Studio


def create_app(args):
    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    return app


def main():
    if "--self-test" in sys.argv:
        # 发行包自检只创建临时草稿，不接管游戏，也不读取当前玩家存档。
        app = create_app([APP_NAME, "-platform", "offscreen"])
        with TemporaryDirectory() as folder:
            win = Studio(Path(folder) / "test.json")
            win.show()
            app.processEvents()
            if (
                win.windowTitle() != APP_NAME
                or win.guide.panel.windowTitle() != APP_NAME
            ):
                raise RuntimeError("主窗口或小窗标题不匹配")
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
    app = create_app([])
    win = Studio()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
