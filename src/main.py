"""
ManaPool Catalogue Editor — GUI for editing Manapool CSV inventory uploads.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
from PySide6.QtCore import QStringListModel, Qt, QTimer, QThread, Signal as QSignal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QDoubleSpinBox,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStatusBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from column_options import choices_for_column, facet_choices, narrow_bar_columns
from filter_eval import evaluate_rule
from filter_widgets import FilterRuleRow
from pandas_model import ViewBackedPandasModel

DEFAULT_HIDDEN_COLUMNS = frozenset({"product_type", "product_id", "language"})

# ---------------------------------------------------------------------------
# Column width hints (pixels) — short codes get tight columns, name stretches
# ---------------------------------------------------------------------------
COLUMN_WIDTHS: dict[str, int] = {
    "product_type": 90,
    "product_id": 180,
    "set": 50,
    "number": 55,
    "language": 42,
    "finish": 35,
    "condition": 48,
    "market_low": 72,
    "market_price": 78,
    "market_price_foil": 72,
    "price": 65,
    "quantity": 40,
}
STRETCH_COLUMN = "name"

# ---------------------------------------------------------------------------
# Theme setup — Fusion style + explicit dark/light palette
# ---------------------------------------------------------------------------
def _os_is_dark() -> bool:
    """Detect OS dark mode before we override anything."""
    bg = QApplication.palette().window().color()
    return (0.299 * bg.redF() + 0.587 * bg.greenF() + 0.114 * bg.blueF()) < 0.5


def _apply_dark_palette(app: QApplication) -> None:
    p = QPalette()
    p.setColor(QPalette.Window,          QColor(30, 30, 30))
    p.setColor(QPalette.WindowText,      QColor(210, 210, 210))
    p.setColor(QPalette.Base,            QColor(25, 25, 25))
    p.setColor(QPalette.AlternateBase,   QColor(35, 35, 38))
    p.setColor(QPalette.Text,            QColor(210, 210, 210))
    p.setColor(QPalette.Button,          QColor(45, 45, 48))
    p.setColor(QPalette.ButtonText,      QColor(210, 210, 210))
    p.setColor(QPalette.BrightText,      QColor(255, 255, 255))
    p.setColor(QPalette.Highlight,       QColor(42, 100, 150))
    p.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.ToolTipBase,     QColor(50, 50, 50))
    p.setColor(QPalette.ToolTipText,     QColor(210, 210, 210))
    p.setColor(QPalette.PlaceholderText, QColor(140, 140, 140))
    p.setColor(QPalette.Mid,             QColor(60, 60, 64))
    p.setColor(QPalette.Dark,            QColor(35, 35, 35))
    p.setColor(QPalette.Light,           QColor(70, 70, 70))
    p.setColor(QPalette.Link,            QColor(90, 176, 247))
    # Disabled state
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.WindowText, QColor(110, 110, 110))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.Text,       QColor(110, 110, 110))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ButtonText, QColor(110, 110, 110))
    app.setPalette(p)


def _apply_light_palette(app: QApplication) -> None:
    p = QPalette()
    p.setColor(QPalette.Window,          QColor(240, 240, 240))
    p.setColor(QPalette.WindowText,      QColor(20, 20, 20))
    p.setColor(QPalette.Base,            QColor(255, 255, 255))
    p.setColor(QPalette.AlternateBase,   QColor(245, 247, 250))
    p.setColor(QPalette.Text,            QColor(20, 20, 20))
    p.setColor(QPalette.Button,          QColor(230, 230, 230))
    p.setColor(QPalette.ButtonText,      QColor(20, 20, 20))
    p.setColor(QPalette.Highlight,       QColor(0, 120, 212))
    p.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.PlaceholderText, QColor(130, 130, 130))
    p.setColor(QPalette.Mid,             QColor(190, 190, 190))
    p.setColor(QPalette.Link,            QColor(3, 102, 214))
    app.setPalette(p)


APP_STYLESHEET = """
QMainWindow { font-size: 13px; }
QTableView {
    font-size: 13px;
    gridline-color: palette(mid);
    selection-background-color: palette(highlight);
    selection-color: palette(highlighted-text);
}
QHeaderView::section {
    background-color: palette(button);
    color: palette(button-text);
    border: none;
    border-right: 1px solid palette(mid);
    border-bottom: 1px solid palette(mid);
    padding: 5px 8px;
    font-weight: 600;
    font-size: 12px;
}
QGroupBox {
    font-weight: 600;
    border: 1px solid palette(mid);
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}
QStatusBar { font-size: 12px; }
QPushButton { padding: 5px 14px; border-radius: 4px; }
QComboBox { padding: 3px 6px; }
QLineEdit { padding: 3px 6px; }
"""


# Semantic colour tokens resolved at startup
class _C:
    hint = "#999"
    link = "#5ab0f7"
    sep = "#555"
    err = "#f77"
    ok = "#6d6"

    @classmethod
    def init(cls, dark: bool) -> None:
        if dark:
            cls.hint = "#aaa"
            cls.link = "#5ab0f7"
            cls.sep = "#555"
            cls.err = "#f77"
            cls.ok = "#6d6"
        else:
            cls.hint = "#777"
            cls.link = "#0366d6"
            cls.sep = "#bbb"
            cls.err = "#c22"
            cls.ok = "#282"


# ---------------------------------------------------------------------------
# Background CSV fetcher for URL imports
# ---------------------------------------------------------------------------
class _CsvFetchWorker(QThread):
    finished = QSignal(str, str)  # (csv_text, error)

    def __init__(self, url: str, cookie: str = "", parent=None):
        super().__init__(parent)
        self._url = url
        self._cookie = cookie

    def run(self):
        try:
            import urllib.request
            req = urllib.request.Request(self._url)
            req.add_header("User-Agent", "ManaPoolCatalogueEditor/1.0")
            if self._cookie:
                req.add_header("Cookie", self._cookie)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read().decode("utf-8-sig")
            if not data.strip():
                self.finished.emit("", "Empty response from server.")
                return
            # Quick sanity check — first line should look like CSV headers
            first_line = data.split("\n", 1)[0]
            if "," not in first_line:
                # Might be HTML login page
                if "<html" in data.lower() or "<!doctype" in data.lower():
                    self.finished.emit("", "Got an HTML page instead of CSV. You may need to provide a session cookie or download the file manually.")
                    return
            self.finished.emit(data, "")
        except Exception as e:
            self.finished.emit("", str(e))


# ---------------------------------------------------------------------------
# ManaPool URL Import Dialog
# ---------------------------------------------------------------------------
class ManaPoolImportDialog(QDialog):
    """Dialog for importing inventory directly from a ManaPool catalog export URL."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import from ManaPool URL")
        self.setMinimumWidth(560)
        self.csv_text: str = ""

        lay = QVBoxLayout(self)

        info = QLabel(
            "Paste a ManaPool catalog export URL below. These look like:\n"
            "https://manapool.com/seller/inventory/export/catalog?condition=NM&set=TFIC\n\n"
            "Since this requires authentication, you have two options:\n"
            "1. Paste your session cookie from your browser (see Help below)\n"
            "2. Download the CSV in your browser, then use File > Open CSV"
        )
        info.setWordWrap(True)
        info.setStyleSheet("font-size: 12px; margin-bottom: 4px;")
        lay.addWidget(info)

        form = QFormLayout()
        self._url_edit = QLineEdit()
        self._url_edit.setPlaceholderText("https://manapool.com/seller/inventory/export/catalog?...")
        self._url_edit.setMinimumHeight(30)
        form.addRow("URL:", self._url_edit)

        self._cookie_edit = QLineEdit()
        self._cookie_edit.setPlaceholderText("Optional — paste cookie header value for authentication")
        self._cookie_edit.setEchoMode(QLineEdit.Password)
        self._cookie_edit.setMinimumHeight(30)
        form.addRow("Cookie:", self._cookie_edit)
        lay.addLayout(form)

        help_btn = QPushButton("How to get your cookie")
        help_btn.setFlat(True)
        help_btn.setStyleSheet(f"text-align: left; color: {_C.link}; font-size: 11px;")
        help_btn.clicked.connect(self._show_cookie_help)
        lay.addWidget(help_btn)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        lay.addWidget(self._status_label)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate
        self._progress.setVisible(False)
        lay.addWidget(self._progress)

        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttons.button(QDialogButtonBox.Ok).setText("Fetch && Import")
        self._buttons.accepted.connect(self._do_fetch)
        self._buttons.rejected.connect(self.reject)
        lay.addWidget(self._buttons)

        self._worker: _CsvFetchWorker | None = None

    def _show_cookie_help(self):
        QMessageBox.information(
            self,
            "How to get your session cookie",
            "1. Log into manapool.com in your browser\n"
            "2. Open Developer Tools (F12)\n"
            "3. Go to the Network tab\n"
            "4. Navigate to any manapool.com page\n"
            "5. Click the first request in the Network tab\n"
            "6. Find the 'Cookie' header in Request Headers\n"
            "7. Copy the entire value and paste it here\n\n"
            "Alternatively, just open the export URL directly in your\n"
            "browser while logged in, save the CSV file, and use\n"
            "File > Open CSV instead.",
        )

    def _do_fetch(self):
        url = self._url_edit.text().strip()
        if not url:
            self._status_label.setText("Please enter a URL.")
            return
        parsed = urlparse(url)
        if parsed.hostname and "manapool.com" not in parsed.hostname:
            self._status_label.setText("URL does not appear to be a manapool.com URL.")
            return

        self._buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        self._progress.setVisible(True)
        self._status_label.setText("Fetching…")
        self._status_label.setStyleSheet("font-size: 12px;")

        cookie = self._cookie_edit.text().strip()
        self._worker = _CsvFetchWorker(url, cookie, self)
        self._worker.finished.connect(self._on_fetch_done)
        self._worker.start()

    def _on_fetch_done(self, csv_text: str, error: str):
        self._progress.setVisible(False)
        self._buttons.button(QDialogButtonBox.Ok).setEnabled(True)
        if error:
            self._status_label.setStyleSheet(f"color: {_C.err}; font-size: 12px;")
            self._status_label.setText(f"Error: {error}")
            return
        self.csv_text = csv_text
        self._status_label.setStyleSheet(f"color: {_C.ok}; font-size: 12px;")
        lines = csv_text.count("\n")
        self._status_label.setText(f"Success — received ~{lines} rows. Importing…")
        self.accept()

EXPECTED_COLUMNS = [
    "quantity",
    "product_type",
    "product_id",
    "name",
    "set",
    "number",
    "language",
    "finish",
    "condition",
    "market_low",
    "market_price",
    "market_price_foil",
    "price",
]

# Column order for display — quantity first, then the rest
DISPLAY_COLUMNS = [
    "quantity",
    "name",
    "set",
    "number",
    "language",
    "finish",
    "condition",
    "market_low",
    "market_price",
    "market_price_foil",
    "price",
    "product_type",
    "product_id",
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ManaPool Catalogue Editor")
        self.resize(1280, 720)

        self._path: Path | None = None
        self._df = pd.DataFrame(columns=EXPECTED_COLUMNS)
        self._model = ViewBackedPandasModel(self._df, list(range(len(self._df))))
        self._rule_rows: list[FilterRuleRow] = []
        self._facet_combos: dict[str, QComboBox] = {}
        self._facet_choice_sets: dict[str, frozenset[str]] = {}
        self._column_visibility_override: dict[str, bool] = {}
        self._hidden_rows: set[int] = set()  # manually hidden source row indices

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(85)
        self._filter_timer.timeout.connect(self._apply_filter_impl)

        self._build_ui()
        self._build_menu()
        self._model.quantity_edited.connect(self._on_quantity_edited)
        self._rebuild_view_columns_menu()
        self._apply_table_column_visibility()
        self._apply_filter_now()

    def _build_menu(self) -> None:
        open_act = QAction("Open CSV…", self)
        open_act.setShortcut(QKeySequence.Open)
        open_act.triggered.connect(self.open_csv)

        import_url_act = QAction("Import from ManaPool URL…", self)
        import_url_act.triggered.connect(self._import_from_url)

        save_act = QAction("Save", self)
        save_act.setShortcut(QKeySequence.Save)
        save_act.triggered.connect(self.save_csv)

        save_as_act = QAction("Save As…", self)
        save_as_act.setShortcut(QKeySequence.SaveAs)
        save_as_act.triggered.connect(self.save_csv_as)

        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(open_act)
        file_menu.addAction(import_url_act)
        file_menu.addSeparator()
        file_menu.addAction(save_act)
        file_menu.addAction(save_as_act)

        view_menu = self.menuBar().addMenu("View")
        self._columns_menu = QMenu("Table columns", self)
        view_menu.addMenu(self._columns_menu)
        view_menu.addSeparator()
        act_show_all_cols = QAction("Show all columns", self)
        act_show_all_cols.triggered.connect(self._show_all_columns)
        view_menu.addAction(act_show_all_cols)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 4, 8, 4)
        root.setSpacing(6)

        filter_box = QGroupBox("Find listings")
        fv = QVBoxLayout(filter_box)
        fv.setSpacing(8)

        self.search = QLineEdit()
        self.search.setMinimumHeight(34)
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search by card name, set code, or collector number…")
        self.search.textChanged.connect(self._schedule_apply_filter)
        fv.addWidget(self.search)

        hint = QLabel(
            "Matches text in name, set, collector number, and product id (even if that column is hidden). "
            "Use Narrow by for exact picks from your file."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {_C.hint}; font-size: 11px;")
        fv.addWidget(hint)

        self._narrow_wrap = QWidget()
        narrow_lay = QHBoxLayout(self._narrow_wrap)
        narrow_lay.setContentsMargins(0, 0, 0, 0)
        narrow_lay.setSpacing(10)
        narrow_lay.addWidget(QLabel("Narrow by"))
        self._facets_host = QWidget()
        self._facets_layout = QHBoxLayout(self._facets_host)
        self._facets_layout.setContentsMargins(0, 0, 0, 0)
        self._facets_layout.setSpacing(8)
        self._facets_layout.addStretch(1)
        narrow_lay.addWidget(self._facets_host, 1)
        fv.addWidget(self._narrow_wrap)

        self._narrow_placeholder = QLabel("Open a CSV to filter by set, condition, and finish.")
        self._narrow_placeholder.setStyleSheet(f"color: {_C.hint}; font-size: 12px;")
        fv.addWidget(self._narrow_placeholder)
        self._rebuild_facets()

        inv_row = QHBoxLayout()
        inv_row.setSpacing(16)
        inv_row.addWidget(QLabel("Show"))
        self._qty_group = QButtonGroup(self)
        self._qty_all = QRadioButton("Everything")
        self._qty_all.setToolTip("All rows that pass search and Narrow by")
        self._qty_zero = QRadioButton("Not listed (qty is 0)")
        self._qty_zero.setToolTip("Only rows with zero quantity — usually what you still need to list")
        self._qty_stock = QRadioButton("In stock (qty ≥ 1)")
        self._qty_stock.setToolTip("Only rows you already have listed with stock")
        for i, rb in enumerate((self._qty_all, self._qty_zero, self._qty_stock)):
            self._qty_group.addButton(rb, i)
            inv_row.addWidget(rb)
        self._qty_all.setChecked(True)
        self._qty_group.idClicked.connect(lambda _: self._schedule_apply_filter())
        inv_row.addStretch(1)
        btn_clear_filters = QPushButton("Reset filters")
        btn_clear_filters.setToolTip("Clear search, Narrow by, quantity choice, and extra rules")
        btn_clear_filters.clicked.connect(self._reset_all_filters)
        inv_row.addWidget(btn_clear_filters)
        fv.addLayout(inv_row)

        token_row = QHBoxLayout()
        token_row.setSpacing(16)
        token_row.addWidget(QLabel("Names"))
        self._token_group = QButtonGroup(self)
        self._token_all = QRadioButton("All cards")
        self._token_all.setToolTip("Single- and double-faced rows")
        self._token_single = QRadioButton("Single-faced only")
        self._token_single.setToolTip("Hide rows whose name contains // (double-faced / transform)")
        self._token_double = QRadioButton("Double-faced only (has //)")
        self._token_double.setToolTip("Only rows with // in the name (e.g. Front // Back)")
        for i, rb in enumerate((self._token_all, self._token_single, self._token_double)):
            self._token_group.addButton(rb, i)
            token_row.addWidget(rb)
        self._token_all.setChecked(True)
        self._token_group.idClicked.connect(lambda _: self._schedule_apply_filter())
        token_row.addStretch(1)
        fv.addLayout(token_row)

        self._advanced_btn = QPushButton("Extra rules — show")
        self._advanced_btn.setCheckable(True)
        self._advanced_btn.setFlat(True)
        self._advanced_btn.setStyleSheet(f"text-align: left; color: {_C.link};")
        self._advanced_btn.toggled.connect(self._on_advanced_toggled)
        fv.addWidget(self._advanced_btn)

        self._advanced_panel = QWidget()
        adv_outer = QVBoxLayout(self._advanced_panel)
        adv_outer.setContentsMargins(0, 8, 0, 0)
        adv_help = QLabel(
            "Optional. Use this when search and Narrow by are not enough. "
            "Rules combine with everything above."
        )
        adv_help.setWordWrap(True)
        adv_help.setStyleSheet(f"color: {_C.hint}; font-size: 11px;")
        adv_outer.addWidget(adv_help)

        adv_header = QHBoxLayout()
        adv_header.addWidget(QLabel("If you add multiple rules:"))
        self.rule_match = QComboBox()
        self.rule_match.setMinimumWidth(220)
        self.rule_match.addItem("Every rule must match", "and")
        self.rule_match.addItem("Any one rule is enough", "or")
        self.rule_match.currentIndexChanged.connect(self._schedule_apply_filter)
        adv_header.addWidget(self.rule_match)
        adv_header.addStretch(1)
        btn_add = QPushButton("Add a rule")
        btn_add.clicked.connect(self._add_filter_row)
        adv_header.addWidget(btn_add)
        btn_clear_rules = QPushButton("Remove all rules")
        btn_clear_rules.clicked.connect(self._clear_filter_rules)
        adv_header.addWidget(btn_clear_rules)
        adv_outer.addLayout(adv_header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(100)
        scroll.setMaximumHeight(220)
        scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        rules_host = QWidget()
        self._rules_layout = QVBoxLayout(rules_host)
        self._rules_layout.setContentsMargins(0, 4, 0, 4)
        self._rules_layout.addStretch(1)
        scroll.setWidget(rules_host)
        adv_outer.addWidget(scroll)
        self._rules_scroll = scroll
        self._rules_host = rules_host

        self._advanced_panel.setVisible(False)
        fv.addWidget(self._advanced_panel)

        # --- Row hide controls ---
        hide_row = QHBoxLayout()
        hide_row.setSpacing(10)
        self._btn_hide = QPushButton("Hide selected rows")
        self._btn_hide.setToolTip("Remove selected rows from view (data is preserved, just hidden)")
        self._btn_hide.clicked.connect(self._hide_selected_rows)
        hide_row.addWidget(self._btn_hide)

        self._auto_hide_cb = QCheckBox("Auto-hide after quantity edit")
        self._auto_hide_cb.setToolTip(
            "When you edit a row's quantity, it automatically hides from view.\n"
            "Useful for working through a list — set qty then move to the next card."
        )
        hide_row.addWidget(self._auto_hide_cb)

        hide_row.addStretch(1)
        self._hidden_label = QLabel("")
        self._hidden_label.setStyleSheet(f"color: {_C.hint}; font-size: 12px;")
        hide_row.addWidget(self._hidden_label)
        self._btn_unhide = QPushButton("Show all hidden")
        self._btn_unhide.setToolTip("Bring back all manually hidden rows")
        self._btn_unhide.clicked.connect(self._unhide_all_rows)
        self._btn_unhide.setVisible(False)
        hide_row.addWidget(self._btn_unhide)
        fv.addLayout(hide_row)

        root.addWidget(filter_box)

        self.table = QTableView()
        self.table.setModel(self._model)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.ExtendedSelection)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(True)
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        hh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._on_header_context_menu)
        hh.setMinimumSectionSize(40)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._apply_column_widths()
        self.table.selectionModel().selectionChanged.connect(lambda: self._update_status())
        root.addWidget(self.table, 1)

        bulk = QGroupBox("Bulk actions")
        bulk_hint = QLabel("Applies to selected rows, or all filtered rows if nothing is selected.")
        bulk_hint.setStyleSheet(f"color: {_C.hint}; font-size: 11px; margin-bottom: 2px;")
        bl = QVBoxLayout(bulk)
        bl.setSpacing(6)
        bl.addWidget(bulk_hint)

        bulk_cols = QHBoxLayout()
        bulk_cols.setSpacing(16)

        # --- Quantity column ---
        qty_form = QFormLayout()
        qty_form.setSpacing(4)
        self.bulk_qty = QSpinBox()
        self.bulk_qty.setRange(0, 999_999)
        self.bulk_qty.setValue(1)
        qty_form.addRow("Quantity:", self.bulk_qty)
        btn_qty = QPushButton("Apply quantity")
        btn_qty.clicked.connect(self._bulk_set_quantity)
        qty_form.addRow(btn_qty)
        bulk_cols.addLayout(qty_form)

        # Vertical separator
        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.VLine)
        sep1.setStyleSheet(f"color: {_C.sep};")
        bulk_cols.addWidget(sep1)

        # --- Price column ---
        price_form = QFormLayout()
        price_form.setSpacing(4)
        self.price_source = QComboBox()
        self.price_source.addItems(
            [
                "market_price",
                "market_low",
                "market_price_foil",
                "max(market_price, market_low)",
            ]
        )
        price_form.addRow("Source:", self.price_source)
        btn_price = QPushButton("Fill price from market")
        btn_price.clicked.connect(self._bulk_fill_price_from_market)
        price_form.addRow(btn_price)

        self.mult_spin = QDoubleSpinBox()
        self.mult_spin.setRange(0.01, 999.0)
        self.mult_spin.setValue(1.0)
        self.mult_spin.setDecimals(3)
        self.mult_spin.setSingleStep(0.05)
        price_form.addRow("Multiply ×", self.mult_spin)
        btn_mult = QPushButton("Apply multiplier")
        btn_mult.clicked.connect(self._bulk_multiply_price)
        price_form.addRow(btn_mult)

        self.custom_price = QDoubleSpinBox()
        self.custom_price.setRange(0.0, 999_999.0)
        self.custom_price.setDecimals(2)
        self.custom_price.setValue(0.25)
        price_form.addRow("Fixed price:", self.custom_price)
        btn_fix = QPushButton("Set fixed price")
        btn_fix.clicked.connect(self._bulk_fixed_price)
        price_form.addRow(btn_fix)
        bulk_cols.addLayout(price_form)

        # Vertical separator
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.VLine)
        sep2.setStyleSheet(f"color: {_C.sep};")
        bulk_cols.addWidget(sep2)

        # --- Quick actions column ---
        quick = QVBoxLayout()
        quick.setSpacing(6)
        quick_label = QLabel("Quick actions")
        quick_label.setStyleSheet("font-weight: 600; font-size: 12px;")
        quick.addWidget(quick_label)
        q1 = QPushButton("List: qty=1 + market price")
        q1.setToolTip("Set quantity to 1 and fill price from market_price for target rows")
        q1.clicked.connect(self._quick_list_common)
        quick.addWidget(q1)
        q2 = QPushButton("Round prices to 2 decimals")
        q2.clicked.connect(self._bulk_round_prices)
        quick.addWidget(q2)
        q3 = QPushButton("Best face price")
        q3.setToolTip(
            "For double-faced cards (e.g. Food // Clue), check if the single-faced\n"
            "version (Food) has a higher market price and use the best one.\n"
            "Helps avoid underpricing when a card face has better value alone."
        )
        q3.clicked.connect(self._bulk_best_face_price)
        quick.addWidget(q3)
        quick.addStretch(1)
        bulk_cols.addLayout(quick)
        bulk_cols.addStretch(1)

        bl.addLayout(bulk_cols)
        root.addWidget(bulk)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self._update_status()

    def _apply_column_widths(self) -> None:
        """Distribute column widths proportionally. Name gets leftover space."""
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        cols = list(self._df.columns)
        # Calculate how much space the fixed columns need
        fixed_total = 0
        name_idx = None
        for i, col in enumerate(cols):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
            if col == STRETCH_COLUMN:
                name_idx = i
            elif col in COLUMN_WIDTHS:
                w = COLUMN_WIDTHS[col]
                self.table.setColumnWidth(i, w)
                if self._is_column_visible(col):
                    fixed_total += w
            else:
                self.table.setColumnWidth(i, 100)
                if self._is_column_visible(col):
                    fixed_total += 100
        # Give the name column remaining space, capped so right columns breathe
        if name_idx is not None:
            table_w = self.table.viewport().width() or self.table.width() - 2
            name_w = max(200, table_w - fixed_total - 20)
            # Cap so right-side columns aren't squished on wide screens
            name_w = min(name_w, 450)
            self.table.setColumnWidth(name_idx, name_w)
        # Stretch the very last visible column to fill remaining gap
        hh.setStretchLastSection(True)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)

    # --- Row hide/show -----------------------------------------------------------

    def _hide_selected_rows(self) -> None:
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            self.status.showMessage("No rows selected to hide.", 3000)
            return
        for ix in sel:
            src = self._model.source_row_for_view_row(ix.row())
            self._hidden_rows.add(src)
        self._apply_filter_now()
        self._update_hidden_label()

    def _unhide_all_rows(self) -> None:
        self._hidden_rows.clear()
        self._apply_filter_now()
        self._update_hidden_label()

    def _update_hidden_label(self) -> None:
        n = len(self._hidden_rows)
        if n > 0:
            self._hidden_label.setText(f"{n} row{'s' if n != 1 else ''} hidden")
            self._btn_unhide.setVisible(True)
        else:
            self._hidden_label.setText("")
            self._btn_unhide.setVisible(False)

    def _on_quantity_edited(self, source_row: int) -> None:
        """Called by the model when a quantity cell is edited."""
        if self._auto_hide_cb.isChecked():
            self._hidden_rows.add(source_row)
            self._apply_filter_now()
            self._update_hidden_label()

    # -------------------------------------------------------------------------

    def _quick_search_columns(self) -> list[str]:
        return [c for c in ("name", "set", "number", "product_id") if c in self._df.columns]

    def _on_advanced_toggled(self, expanded: bool) -> None:
        self._advanced_panel.setVisible(expanded)
        self._advanced_btn.setText("Extra rules — hide" if expanded else "Extra rules — show")

    def _reset_all_filters(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        for cb in self._facet_combos.values():
            cb.blockSignals(True)
            cb.setCurrentIndex(0)
            cb.blockSignals(False)
        self._qty_all.setChecked(True)
        self._clear_filter_rules()
        self.rule_match.blockSignals(True)
        self.rule_match.setCurrentIndex(0)
        self.rule_match.blockSignals(False)
        self._advanced_btn.setChecked(False)
        self._token_all.setChecked(True)
        self._hidden_rows.clear()
        self._update_hidden_label()
        self._apply_filter_now()

    def _is_column_visible(self, col: str) -> bool:
        if col in self._column_visibility_override:
            return self._column_visibility_override[col]
        return col not in DEFAULT_HIDDEN_COLUMNS

    def _on_column_visibility_toggled(self, col: str, visible: bool) -> None:
        self._column_visibility_override[col] = visible
        self._apply_table_column_visibility()

    def _apply_table_column_visibility(self) -> None:
        hh = self.table.horizontalHeader()
        for i, col in enumerate(self._df.columns):
            hh.setSectionHidden(i, not self._is_column_visible(col))

    def _rebuild_view_columns_menu(self) -> None:
        self._columns_menu.clear()
        for col in self._df.columns:
            act = QAction(col, self)
            act.setCheckable(True)
            act.setChecked(self._is_column_visible(col))
            act.toggled.connect(lambda checked, c=col: self._on_column_visibility_toggled(c, checked))
            self._columns_menu.addAction(act)

    def _show_all_columns(self) -> None:
        for col in self._df.columns:
            self._column_visibility_override[col] = True
        self._rebuild_view_columns_menu()
        self._apply_table_column_visibility()

    def _on_header_context_menu(self, pos) -> None:
        menu = QMenu(self)
        for col in self._df.columns:
            act = QAction(col, self)
            act.setCheckable(True)
            act.setChecked(self._is_column_visible(col))
            act.toggled.connect(lambda checked, c=col: self._on_column_visibility_toggled(c, checked))
            menu.addAction(act)
        menu.addSeparator()
        show_all = QAction("Show all columns", self)
        show_all.triggered.connect(self._show_all_columns)
        menu.addAction(show_all)
        header = self.table.horizontalHeader()
        menu.exec(header.mapToGlobal(pos))

    def _token_face_mask(self) -> pd.Series:
        n = len(self._df)
        idx = range(n)
        all_true = pd.Series(True, index=idx)
        if n == 0 or "name" not in self._df.columns:
            return all_true
        names = self._df["name"].fillna("").astype(str)
        has_double = names.str.contains("//", regex=False)
        if self._token_single.isChecked():
            return ~has_double
        if self._token_double.isChecked():
            return has_double
        return all_true

    def _choices_for_column(self, col: str) -> list[str]:
        return choices_for_column(self._df, col)

    def _add_filter_row(self) -> None:
        cols = list(self._df.columns)
        row = FilterRuleRow(cols)
        row.set_choice_provider(self._choices_for_column)
        row.changed.connect(self._schedule_apply_filter)
        row.remove_requested.connect(lambda r=row: self._remove_filter_row(r))
        self._rule_rows.append(row)
        self._rules_layout.insertWidget(self._rules_layout.count() - 1, row)
        self._schedule_apply_filter()

    def _remove_filter_row(self, row: FilterRuleRow) -> None:
        if row not in self._rule_rows:
            return
        self._rule_rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self._schedule_apply_filter()

    def _clear_filter_rules(self) -> None:
        for row in list(self._rule_rows):
            self._remove_filter_row(row)

    def _sync_rule_columns(self) -> None:
        cols = list(self._df.columns)
        for row in self._rule_rows:
            row.set_columns(cols)
            row.set_choice_provider(self._choices_for_column)

    def _clear_layout_widgets(self, layout: QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _wire_csv_combo(self, combo: QComboBox, choices: list[str]) -> None:
        model = QStringListModel(choices)
        comp = QCompleter(combo)
        comp.setModel(model)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.setCompletionMode(QCompleter.PopupCompletion)
        combo.setCompleter(comp)

    def _rebuild_facets(self) -> None:
        self._clear_layout_widgets(self._facets_layout)
        self._facet_combos.clear()
        self._facet_choice_sets.clear()
        pairs = narrow_bar_columns(self._df)
        if self._df.empty or not pairs:
            self._narrow_wrap.setVisible(False)
            self._narrow_placeholder.setVisible(True)
            self._facets_layout.addStretch(1)
            return
        self._narrow_wrap.setVisible(True)
        self._narrow_placeholder.setVisible(False)
        for col, title in pairs:
            vals = facet_choices(self._df, col)
            self._facet_choice_sets[col] = frozenset(vals)
            lab = QLabel(f"{title}:")
            lab.setStyleSheet("font-weight: 500;")
            cb = QComboBox()
            cb.setMinimumWidth(108)
            cb.setMaximumWidth(200)
            cb.addItem("All")
            head = min(200, len(vals))
            for i in range(head):
                cb.addItem(vals[i])
            cb.setEditable(True)
            cb.lineEdit().setPlaceholderText("Pick or type…")
            self._wire_csv_combo(cb, vals)
            cb.lineEdit().textEdited.connect(self._schedule_apply_filter)
            cb.currentIndexChanged.connect(self._schedule_apply_filter)
            cb.setProperty("facet_column", col)
            self._facet_combos[col] = cb
            self._facets_layout.addWidget(lab)
            self._facets_layout.addWidget(cb)
        self._facets_layout.addStretch(1)

    def _facet_mask(self) -> pd.Series:
        n = len(self._df)
        m = pd.Series(True, index=range(n))
        if n == 0:
            return m
        for col, cb in self._facet_combos.items():
            if col not in self._df.columns:
                continue
            t = cb.currentText().strip()
            if not t or t == "All":
                continue
            s = self._df[col]
            as_str = s.astype(str).str.strip()
            known = self._facet_choice_sets.get(col, frozenset())
            tl = t.lower()
            if t in known:
                m &= as_str == t
            else:
                ci_hits = [x for x in known if x.lower() == tl]
                if len(ci_hits) == 1:
                    m &= as_str == ci_hits[0]
                else:
                    m &= as_str.str.lower().str.contains(tl, regex=False, na=False)
        return m

    def _quantity_preset_mask(self) -> pd.Series:
        n = len(self._df)
        idx = range(n)
        all_true = pd.Series(True, index=idx)
        if n == 0 or "quantity" not in self._df.columns:
            return all_true
        q = self._df["quantity"]
        if self._qty_zero.isChecked():
            return q == 0
        if self._qty_stock.isChecked():
            return q > 0
        return all_true

    def _schedule_apply_filter(self) -> None:
        self._filter_timer.start()

    def _apply_filter_now(self) -> None:
        self._filter_timer.stop()
        self._apply_filter_impl()

    def _filter_mask(self) -> pd.Series:
        n = len(self._df)
        if n == 0:
            return pd.Series([], dtype=bool)
        m = pd.Series(True, index=range(n))
        q = self.search.text().strip().lower()
        if q:
            cols = self._quick_search_columns()
            if cols:
                sub = self._df[cols].fillna("").astype(str).apply(lambda r: " ".join(r).lower(), axis=1)
                m &= sub.str.contains(q, regex=False)

        m &= self._facet_mask()
        m &= self._quantity_preset_mask()
        m &= self._token_face_mask()

        # Manually hidden rows
        if self._hidden_rows:
            hidden_mask = pd.Series(True, index=range(n))
            for r in self._hidden_rows:
                if 0 <= r < n:
                    hidden_mask.iat[r] = False
            m &= hidden_mask

        active_masks: list[pd.Series] = []
        for row in self._rule_rows:
            op = row.current_op()
            if op == "noop":
                continue
            lo, hi = row.between_min_max()
            cm = evaluate_rule(
                self._df,
                row.current_column(),
                op,
                row.text_value(),
                lo,
                hi,
            )
            active_masks.append(cm)

        if active_masks:
            mode = self.rule_match.currentData()
            if mode == "or":
                combined = active_masks[0].copy()
                for x in active_masks[1:]:
                    combined |= x
            else:
                combined = active_masks[0].copy()
                for x in active_masks[1:]:
                    combined &= x
            m &= combined

        return m

    def _apply_filter_impl(self) -> None:
        mask = self._filter_mask()
        indices = [i for i, ok in enumerate(mask.tolist()) if ok]
        self._model.set_view_indices(indices)
        self._update_status()

    def _target_source_rows(self) -> list[int]:
        sel = self.table.selectionModel().selectedRows()
        if sel:
            return [self._model.source_row_for_view_row(ix.row()) for ix in sel]
        return self._model.view_indices()

    def _confirm_bulk(self, action_desc: str) -> list[int] | None:
        """Get target rows and confirm with user. Returns rows or None if cancelled."""
        rows = self._target_source_rows()
        if not rows:
            self.status.showMessage("No rows to act on.", 3000)
            return None
        sel = self.table.selectionModel().selectedRows()
        scope = f"{len(rows)} selected rows" if sel else f"all {len(rows)} filtered rows"
        r = QMessageBox.question(
            self,
            "Confirm bulk action",
            f"{action_desc} on {scope}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if r != QMessageBox.Yes:
            return None
        return rows

    def _coerce_numeric(self, series: pd.Series) -> pd.Series:
        return pd.to_numeric(series, errors="coerce")

    def _price_from_source_row(self, src_row: int, mode: str) -> float | None:
        row = self._df.iloc[src_row]
        ml = self._coerce_numeric(pd.Series([row.get("market_low")])).iloc[0]
        mp = self._coerce_numeric(pd.Series([row.get("market_price")])).iloc[0]
        mf = self._coerce_numeric(pd.Series([row.get("market_price_foil")])).iloc[0]

        if mode == "market_price":
            v = mp
        elif mode == "market_low":
            v = ml
        elif mode == "market_price_foil":
            v = mf
        elif mode == "max(market_price, market_low)":
            vals = [x for x in (mp, ml) if pd.notna(x)]
            v = max(vals) if vals else float("nan")
        else:
            v = float("nan")
        if pd.isna(v):
            return None
        return float(v)

    def _bulk_set_quantity(self) -> None:
        q = int(self.bulk_qty.value())
        rows = self._confirm_bulk(f"Set quantity to {q}")
        if rows is None:
            return
        for r in rows:
            self._df.iat[r, self._df.columns.get_loc("quantity")] = q
        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()
        self.status.showMessage(f"Set quantity to {q} on {len(rows)} rows.", 3000)

    def _bulk_fill_price_from_market(self) -> None:
        mode = self.price_source.currentText()
        rows = self._confirm_bulk(f"Fill price from {mode}")
        if rows is None:
            return
        pcol = self._df.columns.get_loc("price")
        filled = 0
        for r in rows:
            v = self._price_from_source_row(r, mode)
            if v is not None:
                self._df.iat[r, pcol] = round(v, 2)
                filled += 1
        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()
        self.status.showMessage(f"Filled price on {filled}/{len(rows)} rows from {mode}.", 3000)

    def _bulk_multiply_price(self) -> None:
        mult = float(self.mult_spin.value())
        rows = self._confirm_bulk(f"Multiply prices by {mult}")
        if rows is None:
            return
        pcol = self._df.columns.get_loc("price")
        for r in rows:
            cur = self._df.iat[r, pcol]
            try:
                base = float(cur) if pd.notna(cur) else 0.0
            except (TypeError, ValueError):
                base = 0.0
            self._df.iat[r, pcol] = round(base * mult, 2)
        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()
        self.status.showMessage(f"Multiplied prices by {mult} on {len(rows)} rows.", 3000)

    def _bulk_fixed_price(self) -> None:
        p = round(float(self.custom_price.value()), 2)
        rows = self._confirm_bulk(f"Set price to {p}")
        if rows is None:
            return
        pcol = self._df.columns.get_loc("price")
        for r in rows:
            self._df.iat[r, pcol] = p
        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()
        self.status.showMessage(f"Set price to {p} on {len(rows)} rows.", 3000)

    def _bulk_round_prices(self) -> None:
        rows = self._confirm_bulk("Round all prices to 2 decimals")
        if rows is None:
            return
        pcol = self._df.columns.get_loc("price")
        for r in rows:
            cur = self._df.iat[r, pcol]
            try:
                base = float(cur) if pd.notna(cur) else 0.0
            except (TypeError, ValueError):
                base = 0.0
            self._df.iat[r, pcol] = round(base, 2)
        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()
        self.status.showMessage(f"Rounded prices on {len(rows)} rows.", 3000)

    def _quick_list_common(self) -> None:
        rows = self._confirm_bulk("Set qty=1 and fill price from market_price")
        if rows is None:
            return
        qcol = self._df.columns.get_loc("quantity")
        pcol = self._df.columns.get_loc("price")
        for r in rows:
            self._df.iat[r, qcol] = 1
            v = self._price_from_source_row(r, "market_price")
            if v is not None:
                self._df.iat[r, pcol] = round(v, 2)
        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()
        self.status.showMessage(f"Quick-listed {len(rows)} rows (qty=1 + market price).", 3000)

    def _build_face_price_index(self) -> dict[tuple[str, str, str, str], float]:
        """Build a lookup: (front_name, set, condition, finish) -> best market_price.

        Scans all rows (single and double-faced) to find the highest market
        price for any card sharing the same front face name, set, condition,
        and finish.
        """
        idx: dict[tuple[str, str, str, str], float] = {}
        if "name" not in self._df.columns:
            return idx
        for i in range(len(self._df)):
            name = str(self._df.iat[i, self._df.columns.get_loc("name")])
            front = name.split(" // ")[0].strip() if " // " in name else name.strip()
            st = str(self._df.iat[i, self._df.columns.get_loc("set")]).strip()
            cond = str(self._df.iat[i, self._df.columns.get_loc("condition")]).strip()
            fin = str(self._df.iat[i, self._df.columns.get_loc("finish")]).strip()
            mp = self._price_from_source_row(i, "market_price")
            ml = self._price_from_source_row(i, "market_low")
            best = max((v for v in (mp, ml) if v is not None), default=None)
            if best is not None:
                key = (front, st, cond, fin)
                if key not in idx or best > idx[key]:
                    idx[key] = best
        return idx

    def _bulk_best_face_price(self) -> None:
        """For double-faced cards, use the best market price among all face variants.

        Example: "Food // Clue" market_price is 0.35, but "Food" alone is 0.71.
        This action sets price to max(own market, single-face market) so you
        don't underprice a card just because it's the double-faced version.
        """
        rows = self._confirm_bulk("Optimize prices using best face variant prices")
        if rows is None:
            return
        if "name" not in self._df.columns:
            self.status.showMessage("No 'name' column found.", 3000)
            return
        face_idx = self._build_face_price_index()
        pcol = self._df.columns.get_loc("price")
        ncol = self._df.columns.get_loc("name")
        scol = self._df.columns.get_loc("set")
        ccol = self._df.columns.get_loc("condition")
        fcol = self._df.columns.get_loc("finish")

        updated = 0
        details: list[str] = []
        for r in rows:
            name = str(self._df.iat[r, ncol])
            front = name.split(" // ")[0].strip() if " // " in name else name.strip()
            st = str(self._df.iat[r, scol]).strip()
            cond = str(self._df.iat[r, ccol]).strip()
            fin = str(self._df.iat[r, fcol]).strip()

            key = (front, st, cond, fin)
            best_market = face_idx.get(key)
            if best_market is None:
                continue

            # Current price
            cur = self._df.iat[r, pcol]
            try:
                cur_price = float(cur) if pd.notna(cur) else 0.0
            except (TypeError, ValueError):
                cur_price = 0.0

            # Own market price
            own_mp = self._price_from_source_row(r, "market_price") or 0.0

            if best_market > own_mp and best_market > cur_price:
                old = cur_price
                self._df.iat[r, pcol] = round(best_market, 2)
                updated += 1
                if len(details) < 20:
                    details.append(f"  {name} ({cond}/{fin}): {old:.2f} -> {best_market:.2f}")

        self._model.mark_dirty()
        self._refresh_visible_rows()
        self._update_status()

        if updated == 0:
            self.status.showMessage("No prices improved — all rows already at best face price.", 4000)
        else:
            msg = f"Updated {updated}/{len(rows)} rows to best face variant price."
            if details:
                detail_text = "\n".join(details)
                if updated > 20:
                    detail_text += f"\n  ... and {updated - 20} more"
                QMessageBox.information(
                    self,
                    "Best face price results",
                    f"{msg}\n\nExamples:\n{detail_text}",
                )
            self.status.showMessage(msg, 5000)

    def _refresh_visible_rows(self) -> None:
        rc = self._model.rowCount()
        cc = self._model.columnCount()
        if rc <= 0 or cc <= 0:
            return
        top_left = self._model.index(0, 0)
        br = self._model.index(rc - 1, cc - 1)
        self._model.dataChanged.emit(top_left, br)

    def _update_status(self) -> None:
        total = len(self._df)
        shown = self._model.rowCount()
        dirty = "  [modified]" if self._model.is_dirty() else ""
        path = self._path.name if self._path else "no file"
        sel = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        sel_text = f"  |  {len(sel)} selected" if sel else ""
        self.status.showMessage(f"{path}  |  {shown} / {total} rows{sel_text}{dirty}")

    def _load_dataframe(self, df: pd.DataFrame, path: Path | None = None) -> None:
        """Common loader: replace the current data and refresh all UI."""
        self._path = path
        self._df = df
        self._hidden_rows.clear()
        self._update_hidden_label()
        self._model = ViewBackedPandasModel(self._df, list(range(len(self._df))))
        self._model.quantity_edited.connect(self._on_quantity_edited)
        self.table.setModel(self._model)
        self.table.selectionModel().selectionChanged.connect(lambda: self._update_status())
        self._apply_column_widths()
        self._rebuild_facets()
        self._sync_rule_columns()
        self._rebuild_view_columns_menu()
        self._apply_table_column_visibility()
        self._apply_filter_now()

    def open_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Manapool CSV", "", "CSV (*.csv);;All files (*.*)"
        )
        if not path:
            return
        try:
            df = pd.read_csv(path, dtype=str)
            df = self._normalize_df(df)
        except Exception as e:
            QMessageBox.critical(self, "Open failed", str(e))
            return
        self._load_dataframe(df, Path(path))

    def _import_from_url(self) -> None:
        dlg = ManaPoolImportDialog(self)
        if dlg.exec() != QDialog.Accepted or not dlg.csv_text:
            return
        try:
            df = pd.read_csv(io.StringIO(dlg.csv_text), dtype=str)
            df = self._normalize_df(df)
        except Exception as e:
            QMessageBox.critical(self, "Import failed", f"Could not parse CSV:\n{e}")
            return
        self._load_dataframe(df)
        self.status.showMessage(f"Imported {len(df)} rows from ManaPool URL", 5000)

    def _normalize_df(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        for c in EXPECTED_COLUMNS:
            if c not in df.columns:
                df[c] = "" if c in ("product_type", "product_id", "name", "set", "number", "language", "finish", "condition") else pd.NA
        extra = [c for c in df.columns if c not in EXPECTED_COLUMNS]
        # Reorder to DISPLAY_COLUMNS order (quantity first, then name, etc.)
        ordered = [c for c in DISPLAY_COLUMNS if c in df.columns]
        ordered += [c for c in extra]
        df = df[ordered]
        for c in ("market_low", "market_price", "market_price_foil", "price"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0).astype(int)
        df["price"] = df["price"].fillna(0.0)
        return df

    def save_csv(self) -> None:
        if self._path is None:
            self.save_csv_as()
            return
        self._write_csv(self._path)

    def save_csv_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save CSV", "", "CSV (*.csv);;All files (*.*)"
        )
        if not path:
            return
        p = Path(path)
        self._write_csv(p)
        self._path = p

    def _write_csv(self, path: Path) -> None:
        try:
            out = self._df.copy()
            if "quantity" in out.columns:
                out["quantity"] = pd.to_numeric(out["quantity"], errors="coerce").fillna(0).astype(int)
            for c in ("market_low", "market_price", "market_price_foil", "price"):
                if c in out.columns:
                    out[c] = out[c].apply(lambda x: "" if pd.isna(x) else round(float(x), 2))
            out.to_csv(path, index=False)
            self._model.mark_clean()
            self._update_status()
        except Exception as e:
            QMessageBox.critical(self, "Save failed", str(e))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_column_widths()

    def closeEvent(self, event) -> None:
        if self._model.is_dirty():
            r = QMessageBox.question(
                self,
                "Unsaved changes",
                "You have unsaved changes. Close anyway?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if r != QMessageBox.Yes:
                event.ignore()
                return
        event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("ManaPool Catalogue Editor")

    # Detect OS theme BEFORE we switch style
    dark = _os_is_dark()

    # Fusion style renders consistently on all platforms
    app.setStyle("Fusion")

    # Apply a proper palette so Fusion looks correct in dark/light
    if dark:
        _apply_dark_palette(app)
    else:
        _apply_light_palette(app)

    _C.init(dark)
    app.setStyleSheet(APP_STYLESHEET)

    # Init model theme colours
    from pandas_model import Theme
    Theme.init(dark)

    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
