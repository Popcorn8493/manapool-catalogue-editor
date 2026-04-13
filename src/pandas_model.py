"""QAbstractTableModel backed by a pandas DataFrame for efficient editing."""

from __future__ import annotations

import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor, QFont


# ---------------------------------------------------------------------------
# Explicit colours — set once at app start by init_theme()
# ---------------------------------------------------------------------------
class Theme:
    dark = True
    # Table cell colours
    text = QColor(220, 220, 220)
    text_dim = QColor(120, 120, 120)       # faded for qty==0 non-editable
    price_zero = QColor(255, 100, 100)     # red for $0
    editable_bg = QColor(45, 50, 35)       # subtle tint on price/qty cells
    qty_positive_fg = QColor(100, 220, 100) # green when qty > 0

    @classmethod
    def init(cls, dark: bool) -> None:
        cls.dark = dark
        if dark:
            cls.text = QColor(210, 210, 210)
            cls.text_dim = QColor(100, 100, 100)
            cls.price_zero = QColor(255, 100, 100)
            cls.editable_bg = QColor(40, 42, 30)
            cls.qty_positive_fg = QColor(80, 200, 80)
        else:
            cls.text = QColor(20, 20, 20)
            cls.text_dim = QColor(160, 160, 160)
            cls.price_zero = QColor(190, 40, 40)
            cls.editable_bg = QColor(255, 255, 225)
            cls.qty_positive_fg = QColor(30, 130, 30)


_BOLD = QFont()
_BOLD.setBold(True)


class PandasTableModel(QAbstractTableModel):
    def __init__(self, df: pd.DataFrame | None = None, parent=None):
        super().__init__(parent)
        self._df = df if df is not None else pd.DataFrame()
        self._dirty = False

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._df)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._df.columns)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        col = index.column()
        row = index.row()
        if row < 0 or row >= len(self._df) or col < 0 or col >= len(self._df.columns):
            return None
        val = self._df.iat[row, col]
        if role in (Qt.DisplayRole, Qt.EditRole):
            if pd.isna(val):
                return ""
            if isinstance(val, (float, int)) and float(val).is_integer() and role == Qt.DisplayRole:
                cname = str(self._df.columns[col])
                if cname in ("quantity",) or (cname == "price" and val == int(val)):
                    return str(int(val))
            return str(val)
        if role == Qt.TextAlignmentRole:
            cname = str(self._df.columns[col])
            if cname in (
                "market_low",
                "market_price",
                "market_price_foil",
                "price",
                "quantity",
            ):
                return Qt.AlignRight | Qt.AlignVCenter
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            return str(self._df.columns[section])
        return str(section + 1)

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.NoItemFlags
        base = Qt.ItemIsSelectable | Qt.ItemIsEnabled
        col = str(self._df.columns[index.column()])
        if col in ("price", "quantity"):
            return base | Qt.ItemIsEditable
        return base

    def setData(self, index: QModelIndex, value, role: int = Qt.EditRole) -> bool:
        if not index.isValid() or role != Qt.EditRole:
            return False
        col = index.column()
        row = index.row()
        cname = str(self._df.columns[col])
        if cname not in ("price", "quantity"):
            return False
        text = str(value).strip() if value is not None else ""
        try:
            if cname == "quantity":
                new_val = int(float(text)) if text else 0
                if new_val < 0:
                    new_val = 0
            else:
                new_val = float(text) if text else 0.0
                if new_val < 0:
                    new_val = 0.0
        except ValueError:
            return False
        self._df.iat[row, col] = new_val
        self._dirty = True
        self.dataChanged.emit(index, index, [Qt.DisplayRole, Qt.EditRole])
        return True

    def dataframe(self) -> pd.DataFrame:
        return self._df

    def set_dataframe(self, df: pd.DataFrame) -> None:
        self.beginResetModel()
        self._df = df.copy()
        self._dirty = False
        self.endResetModel()

    def is_dirty(self) -> bool:
        return self._dirty

    def mark_clean(self) -> None:
        self._dirty = False

    def mark_dirty(self) -> None:
        self._dirty = True


class ViewBackedPandasModel(PandasTableModel):
    """Same as PandasTableModel but rows map through view_indices into source_df."""

    quantity_edited = Signal(int)  # emits source row index after quantity edit

    def __init__(self, source_df: pd.DataFrame, view_indices: list[int], parent=None):
        super().__init__(parent)
        self._source = source_df
        self._view_indices = list(view_indices)
        # Cache column index for quantity to avoid repeated lookups
        try:
            self._qty_ci = list(source_df.columns).index("quantity")
        except ValueError:
            self._qty_ci = -1

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._view_indices)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        src_row = self._view_indices[index.row()]
        col = index.column()
        if src_row < 0 or src_row >= len(self._source):
            return None
        val = self._source.iat[src_row, col]
        cname = str(self._source.columns[col])

        # --- Display / Edit ---
        if role in (Qt.DisplayRole, Qt.EditRole):
            if pd.isna(val):
                return ""
            if isinstance(val, (float, int)) and float(val).is_integer() and role == Qt.DisplayRole:
                if cname in ("quantity",) or (cname == "price" and val == int(val)):
                    return str(int(val))
            return str(val)

        # --- Alignment ---
        if role == Qt.TextAlignmentRole:
            if cname in ("market_low", "market_price", "market_price_foil", "price", "quantity"):
                return Qt.AlignRight | Qt.AlignVCenter

        # --- Background ---
        if role == Qt.BackgroundRole:
            if cname in ("price", "quantity"):
                return Theme.editable_bg

        # --- Foreground ---
        if role == Qt.ForegroundRole:
            # Quantity column: green when stocked, red-ish when zero
            if cname == "quantity":
                try:
                    q = int(val) if pd.notna(val) else 0
                    if q > 0:
                        return Theme.qty_positive_fg
                except (TypeError, ValueError):
                    pass
                return Theme.text

            # Price column: red when zero
            if cname == "price":
                try:
                    p = float(val) if pd.notna(val) else 0.0
                    if p == 0.0:
                        return Theme.price_zero
                except (TypeError, ValueError):
                    pass
                return Theme.text

            # Other columns: dim when qty == 0
            if self._qty_ci >= 0:
                try:
                    qty = self._source.iat[src_row, self._qty_ci]
                    if pd.notna(qty) and int(qty) == 0:
                        return Theme.text_dim
                except (TypeError, ValueError):
                    pass
            return Theme.text

        # --- Font ---
        if role == Qt.FontRole:
            if cname in ("price", "quantity"):
                return _BOLD

        return None

    def setData(self, index: QModelIndex, value, role: int = Qt.EditRole) -> bool:
        if not index.isValid() or role != Qt.EditRole:
            return False
        col = index.column()
        src_row = self._view_indices[index.row()]
        cname = str(self._source.columns[col])
        if cname not in ("price", "quantity"):
            return False
        text = str(value).strip() if value is not None else ""
        try:
            if cname == "quantity":
                new_val = int(float(text)) if text else 0
                if new_val < 0:
                    new_val = 0
            else:
                new_val = float(text) if text else 0.0
                if new_val < 0:
                    new_val = 0.0
        except ValueError:
            return False
        self._source.iat[src_row, col] = new_val
        self._dirty = True
        self.dataChanged.emit(index, index, [Qt.DisplayRole, Qt.EditRole])
        if cname == "quantity":
            self.quantity_edited.emit(src_row)
        return True

    # Friendlier header labels
    _HEADER_LABELS: dict[str, str] = {
        "product_type": "Type",
        "product_id": "Product ID",
        "name": "Card Name",
        "set": "Set",
        "number": "#",
        "language": "Lang",
        "finish": "Fin",
        "condition": "Cond",
        "market_low": "Mkt Low",
        "market_price": "Mkt Price",
        "market_price_foil": "Mkt Foil",
        "price": "Price",
        "quantity": "Qty",
    }

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal:
            raw = str(self._source.columns[section])
            return self._HEADER_LABELS.get(raw, raw)
        return str(section + 1)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._source.columns)

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.NoItemFlags
        base = Qt.ItemIsSelectable | Qt.ItemIsEnabled
        col = str(self._source.columns[index.column()])
        if col in ("price", "quantity"):
            return base | Qt.ItemIsEditable
        return base

    def set_view_indices(self, indices: list[int]) -> None:
        self.beginResetModel()
        self._view_indices = list(indices)
        self.endResetModel()

    def source_row_for_view_row(self, view_row: int) -> int:
        return self._view_indices[view_row]

    def view_indices(self) -> list[int]:
        return list(self._view_indices)

    def source_dataframe(self) -> pd.DataFrame:
        return self._source
