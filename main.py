import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QApplication

from craft import APP_NAME, __version__
from craft.model import BOARDS, TASKS
from craft.sharing import read_share, share_code
from craft.solver import Request, solve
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
            draft = [tuple(TASKS["0.3"]["plan"][0])]
            win.tab(1)
            win.import_draft(*read_share(share_code("0.3", draft)))
            if win.key != "0.3" or win.plan != draft:
                raise RuntimeError("分享码没有恢复对应精通和草稿")
            # 排除参考方案，实际调用随包发布的求解组件。
            request = Request(
                "0.1",
                done=frozenset(),
                counts={"r1": 1, "r3": 1, "r6": 1},
                fixed=(("r6", -1, 1), ("r3", 1, 0)),
                hidden=frozenset({(1, 1)}),
            )
            if not solve(request).plans:
                raise RuntimeError("无法补完工坊残局")
            win.close()
            app.processEvents()
        return
    app = create_app([])
    win = Studio()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
