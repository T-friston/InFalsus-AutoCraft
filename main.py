from PySide6.QtWidgets import QApplication

from craft.workbench import Studio


def main():
    app = QApplication([])
    win = Studio()
    win.show()
    app.exec()


if __name__ == "__main__":
    main()
