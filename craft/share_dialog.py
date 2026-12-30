"""工坊内预览和交换摆法。仅在玩家点复制或粘贴时访问剪贴板。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from .board import Board
from .model import describe, evaluate, index, title
from .sharing import read_share, share_code


class ShareDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.original = studio.key, list(studio.plan)
        self.selected = None
        self.setWindowTitle("拼豆工坊  ·  分享方案")
        self.resize(690, 535)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 16)
        col.setSpacing(10)

        def row():
            line = QHBoxLayout()
            col.addLayout(line)
            return line

        def button(line, text, action):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(action)
            line.addWidget(b)
            return b

        top = row()
        self.name = QLabel()
        self.name.setObjectName("title")
        top.addWidget(self.name, 1)
        self.copy = button(top, "复制分享码", self.copy_code)
        self.preview = Board(True)
        self.preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.preview.fit_plan = True
        self.preview.dark = studio.room_dark
        col.addWidget(self.preview, 1)
        self.stats = QLabel()
        self.stats.setObjectName("blue")
        self.stats.setWordWrap(True)
        col.addWidget(self.stats)
        entry = row()
        self.entry = QLineEdit()
        self.entry.setMaxLength(16001)
        self.entry.setPlaceholderText("在这里粘贴别人发来的分享码")
        self.entry.setClearButtonEnabled(True)
        self.entry.textChanged.connect(self.refresh)
        entry.addWidget(self.entry, 1)
        button(entry, "粘贴分享码", self.paste)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setMinimumHeight(42)
        col.addWidget(self.notice)
        actions = row()
        actions.addStretch()
        button(actions, "关闭", self.reject)
        self.apply = button(actions, "导入到工坊", self.accept)
        self.apply.setObjectName("start")
        self.refresh()

    def refresh(self):
        text = self.entry.text().strip()
        self.selected = None
        self.apply.setEnabled(False)
        try:
            key, plan = read_share(text) if text else self.original
        except ValueError as exc:
            self.copy.setEnabled(False)
            self.name.setText("无法预览")
            self.stats.clear()
            self.preview.load(index(self.original[0]), [])
            self.notice.setText(str(exc))
            return
        self.copy.setEnabled(bool(plan))
        self.name.setText(("导入预览    " if text else "当前草稿    ") + title(key))
        self.preview.hidden_tiles = (
            frozenset()
            if self.studio.full.isChecked()
            else frozenset((self.studio.fog or {}).get(index(key), ()))
        )
        self.preview.load(index(key), plan)
        stats = evaluate(index(key), plan)[0]
        self.stats.setText(
            f"{len(plan)} 颗豆子    基础攻 {stats['atk']:,}    基础防 {stats['def']:,}    "
            f"精通要求    总惩罚为 0    {describe(key)}"
        )
        if text:
            self.selected = key, plan
            self.apply.setEnabled(True)
            if self.studio.drafts.get(key):
                self.notice.setText("导入会替换这项精通已有的草稿，回到工坊可撤销。")
            else:
                self.notice.setText(
                    "导入后会切到这项精通。技能和库存按你自己的进度计算。"
                )
        else:
            self.notice.setText(
                "复制后发给朋友。分享码只含配方、精通编号和豆子摆法。"
                if plan
                else "放好豆子再复制，也可以直接粘贴别人的分享码。"
            )

    def paste(self):
        text = QApplication.clipboard().text()
        self.entry.setText(text)
        self.entry.setCursorPosition(0)
        if not text.strip():
            self.notice.setText("剪贴板里没有分享码。")

    def copy_code(self):
        key, plan = self.selected or self.original
        QApplication.clipboard().setText(share_code(key, plan))
        self.notice.setText("已复制「" + title(key) + "」的分享码，可以发给朋友了。")
