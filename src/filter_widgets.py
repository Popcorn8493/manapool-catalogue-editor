"""Advanced filter rows (optional power filters)."""

from __future__ import annotations

from collections.abc import Callable

from filter_eval import NUMERIC_COLUMNS

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QWidget,
)

TEXT_OPS = [
    ("— no rule", "noop"),
    ("Text includes…", "contains"),
    ("Text excludes…", "not_contains"),
    ("Is exactly…", "eq"),
    ("Is not…", "ne"),
    ("Starts with…", "startswith"),
    ("Ends with…", "endswith"),
    ("Is blank", "empty"),
    ("Is not blank", "not_empty"),
    ("Regex…", "regex"),
    ("Any of (comma list)…", "in_list"),
]

NUMERIC_OPS = [
    ("— no rule", "noop"),
    ("Equals…", "num_eq"),
    ("Not equal…", "num_ne"),
    ("Less than…", "num_lt"),
    ("At most…", "num_le"),
    ("Greater than…", "num_gt"),
    ("At least…", "num_ge"),
    ("Between…", "between"),
    ("No number (empty)", "num_empty"),
    ("Has a number", "num_not_empty"),
]


class FilterRuleRow(QWidget):
    """One optional extra rule when simple filters are not enough."""

    changed = Signal()
    remove_requested = Signal()

    def __init__(self, columns: list[str], parent=None):
        super().__init__(parent)
        self._columns = list(columns)
        self._choice_provider: Callable[[str], list[str]] | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(8)

        self.column = QComboBox()
        self.column.setMinimumWidth(110)
        self.column.setToolTip("Which column to look at")
        for c in self._columns:
            self.column.addItem(c)
        if "name" in self._columns:
            self.column.setCurrentText("name")
        self.column.currentIndexChanged.connect(self._on_column_changed)
        self.column.currentIndexChanged.connect(lambda _: self.changed.emit())

        self.op = QComboBox()
        self.op.setMinimumWidth(150)
        self.op.setToolTip("How to compare")
        self.op.currentIndexChanged.connect(self._on_op_changed)
        self.op.currentIndexChanged.connect(lambda _: self.changed.emit())

        self.stack = QStackedWidget()
        self.val_combo = QComboBox()
        self.val_combo.setEditable(True)
        self.val_combo.setMinimumWidth(200)
        self.val_combo.setInsertPolicy(QComboBox.NoInsert)
        self.val_combo.lineEdit().setPlaceholderText("Pick from list or type…")
        self._choice_model = QStringListModel()
        self._completer = QCompleter(self.val_combo)
        self._completer.setModel(self._choice_model)
        self._completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setCompletionMode(QCompleter.PopupCompletion)
        self.val_combo.setCompleter(self._completer)
        self.val_combo.lineEdit().textEdited.connect(lambda _: self.changed.emit())
        self.val_combo.currentTextChanged.connect(lambda _: self.changed.emit())

        self.val_text = QLineEdit()
        self.val_text.setPlaceholderText("Regex, or NM, LP, …")
        self.val_text.setToolTip("Regular expression, or comma-separated values")
        self.val_text.textChanged.connect(lambda _: self.changed.emit())

        between_w = QWidget()
        bl = QHBoxLayout(between_w)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        self.val_min_edit = QLineEdit()
        self.val_min_edit.setPlaceholderText("Low")
        self.val_min_edit.setFixedWidth(88)
        self.val_max_edit = QLineEdit()
        self.val_max_edit.setPlaceholderText("High")
        self.val_max_edit.setFixedWidth(88)
        for ed in (self.val_min_edit, self.val_max_edit):
            ed.textChanged.connect(lambda _: self.changed.emit())
        bl.addWidget(QLabel("From"))
        bl.addWidget(self.val_min_edit)
        bl.addWidget(QLabel("to"))
        bl.addWidget(self.val_max_edit)

        self.stack.addWidget(self.val_combo)
        self.stack.addWidget(between_w)
        self.stack.addWidget(self.val_text)

        lay.addWidget(QLabel("Field"))
        lay.addWidget(self.column)
        lay.addWidget(QLabel("Match"))
        lay.addWidget(self.op)
        lay.addWidget(self.stack, 1)

        rm = QPushButton("Remove")
        rm.setToolTip("Remove this rule")
        rm.clicked.connect(self.remove_requested.emit)
        lay.addWidget(rm)

        self._on_column_changed()

    def set_choice_provider(self, fn: Callable[[str], list[str]] | None) -> None:
        self._choice_provider = fn
        self._reload_choices()

    def set_columns(self, columns: list[str]) -> None:
        cur = self.current_column()
        self._columns = list(columns)
        self.column.blockSignals(True)
        self.column.clear()
        for c in self._columns:
            self.column.addItem(c)
        if cur in self._columns:
            self.column.setCurrentText(cur)
        elif "name" in self._columns:
            self.column.setCurrentText("name")
        elif self.column.count():
            self.column.setCurrentIndex(0)
        self.column.blockSignals(False)
        self._on_column_changed()

    def current_column(self) -> str:
        if self.column.currentIndex() < 0:
            return ""
        return self.column.currentText()

    def _is_numeric_column(self) -> bool:
        return self.current_column() in NUMERIC_COLUMNS

    def _on_column_changed(self) -> None:
        self.op.blockSignals(True)
        self.op.clear()
        if self._is_numeric_column():
            for label, key in NUMERIC_OPS:
                self.op.addItem(label, key)
        else:
            for label, key in TEXT_OPS:
                self.op.addItem(label, key)
        self.op.blockSignals(False)
        self._on_op_changed()

    def current_op(self) -> str:
        i = self.op.currentIndex()
        if i < 0:
            return "noop"
        d = self.op.currentData()
        return d if d is not None else "noop"

    def _value_page_for_op(self, op: str) -> int:
        if op == "between":
            return 1
        if op in ("regex", "in_list"):
            return 2
        return 0

    def _on_op_changed(self) -> None:
        op = self.current_op()
        self.stack.setCurrentIndex(self._value_page_for_op(op))
        if op in ("empty", "not_empty", "num_empty", "num_not_empty", "noop"):
            self.val_combo.setEnabled(False)
            self.val_text.setEnabled(False)
            self.val_min_edit.setEnabled(False)
            self.val_max_edit.setEnabled(False)
        elif op == "between":
            self.val_combo.setEnabled(False)
            self.val_text.setEnabled(False)
            self.val_min_edit.setEnabled(True)
            self.val_max_edit.setEnabled(True)
        elif op in ("regex", "in_list"):
            self.val_combo.setEnabled(False)
            self.val_text.setEnabled(True)
            self.val_min_edit.setEnabled(False)
            self.val_max_edit.setEnabled(False)
        else:
            self.val_combo.setEnabled(True)
            self.val_text.setEnabled(True)
            self.val_min_edit.setEnabled(False)
            self.val_max_edit.setEnabled(False)
        if self._value_page_for_op(op) == 0:
            self._reload_choices()

    def _reload_choices(self) -> None:
        if self._value_page_for_op(self.current_op()) != 0:
            if self._choice_provider:
                vals = self._choice_provider(self.current_column())
                self._choice_model.setStringList(vals)
            else:
                self._choice_model.setStringList([])
            return
        col = self.current_column()
        prev = self.val_combo.currentText().strip()
        if self._choice_provider is None:
            self._choice_model.setStringList([])
            self.val_combo.clear()
            return
        vals = self._choice_provider(col)
        self._choice_model.setStringList(vals)
        self.val_combo.blockSignals(True)
        self.val_combo.clear()
        head = min(250, len(vals))
        for i in range(head):
            self.val_combo.addItem(vals[i])
        if prev:
            self.val_combo.setEditText(prev)
        else:
            self.val_combo.lineEdit().clear()
        self.val_combo.blockSignals(False)

    def is_rule_enabled(self) -> bool:
        return True

    def text_value(self) -> str:
        op = self.current_op()
        if op in ("regex", "in_list"):
            return self.val_text.text().strip()
        if op == "between":
            return ""
        return self.val_combo.currentText().strip()

    def between_min_max(self) -> tuple[float | None, float | None]:
        lo_s = self.val_min_edit.text().strip()
        hi_s = self.val_max_edit.text().strip()
        lo = float(lo_s) if lo_s else None
        hi = float(hi_s) if hi_s else None
        return (lo, hi)
