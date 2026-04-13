"""Distinct values from a DataFrame for filters and combos."""

from __future__ import annotations

import pandas as pd

from filter_eval import NUMERIC_COLUMNS

MAX_STRING_CHOICES = 4000
MAX_NUMERIC_CHOICES = 500
MAX_FACET_STRING_UNIQUES = 5000


def distinct_string_values(series: pd.Series, max_items: int = MAX_STRING_CHOICES) -> list[str]:
    s = series.dropna().astype(str).str.strip()
    s = s[(s != "") & (s.str.lower() != "nan")]
    out = sorted(frozenset(s), key=str.casefold)
    return out[:max_items]


def distinct_numeric_pretty(series: pd.Series, max_items: int = MAX_NUMERIC_CHOICES) -> list[str]:
    n = pd.to_numeric(series, errors="coerce").dropna()
    if n.empty:
        return []
    uniq = sorted(frozenset(n.tolist()), key=lambda x: (float(x), str(x)))
    out: list[str] = []
    for v in uniq:
        fv = float(v)
        if fv == int(fv):
            out.append(str(int(fv)))
        else:
            out.append(f"{fv:.4g}")
    return out[:max_items]


def choices_for_column(df: pd.DataFrame, col: str) -> list[str]:
    if col not in df.columns or len(df) == 0:
        return []
    if col in NUMERIC_COLUMNS:
        return distinct_numeric_pretty(df[col])
    return distinct_string_values(df[col])


# Main filter bar: only these, in order (inventory-friendly).
NARROW_BAR: list[tuple[str, str]] = [
    ("set", "Set"),
    ("condition", "Condition"),
    ("finish", "Finish"),
    ("language", "Language"),
]


def narrow_bar_columns(df: pd.DataFrame) -> list[tuple[str, str]]:
    """(column_key, short_label) pairs for the primary 'Narrow by' row."""
    if df.empty or not len(df.columns):
        return []
    return [(c, lab) for c, lab in NARROW_BAR if c in df.columns]


def facet_columns_for_dataframe(df: pd.DataFrame) -> list[str]:
    """Non-numeric columns to show as quick facet dropdowns, in sensible order."""
    if df.empty or not len(df.columns):
        return []
    priority = [
        "set",
        "condition",
        "finish",
        "language",
        "product_type",
    ]
    seen: set[str] = set()
    ordered: list[str] = []
    for c in priority:
        if c in df.columns and c not in NUMERIC_COLUMNS:
            ordered.append(c)
            seen.add(c)
    for c in df.columns:
        if c in NUMERIC_COLUMNS or c in seen:
            continue
        nuniq = df[c].nunique(dropna=True)
        if nuniq == 0:
            continue
        if nuniq <= 80:
            ordered.append(c)
            seen.add(c)
    return ordered


def facet_choices(df: pd.DataFrame, col: str) -> list[str]:
    return distinct_string_values(df[col], max_items=MAX_FACET_STRING_UNIQUES)
