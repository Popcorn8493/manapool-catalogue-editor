"""Evaluate a single column filter rule against a DataFrame."""

from __future__ import annotations

import re

import pandas as pd

NUMERIC_COLUMNS = frozenset(
    {"market_low", "market_price", "market_price_foil", "price", "quantity"}
)


def _idx(df: pd.DataFrame) -> range:
    return range(len(df))


def evaluate_rule(
    df: pd.DataFrame,
    col: str,
    op: str,
    text_val: str,
    between_lo: float | None,
    between_hi: float | None,
) -> pd.Series:
    """Return boolean Series (position index 0..n-1) for rows matching the rule."""
    n = len(df)
    idx = _idx(df)
    all_true = pd.Series(True, index=idx)
    if n == 0 or op == "noop" or not col or col not in df.columns:
        return all_true

    if col in NUMERIC_COLUMNS:
        return _numeric_mask(df, col, op, text_val, between_lo, between_hi)
    return _text_mask(df, col, op, text_val)


def _text_mask(df: pd.DataFrame, col: str, op: str, text_val: str) -> pd.Series:
    idx = _idx(df)
    all_true = pd.Series(True, index=idx)
    s = df[col]
    as_str = s.astype(str)
    lower = as_str.str.lower()
    q = text_val.lower().strip()

    if op == "empty":
        return s.isna() | (as_str.str.strip() == "") | (as_str == "nan")
    if op == "not_empty":
        return ~(s.isna() | (as_str.str.strip() == "") | (as_str == "nan"))

    if op == "contains":
        return lower.str.contains(re.escape(q), regex=True, na=False) if q else all_true
    if op == "not_contains":
        return ~lower.str.contains(re.escape(q), regex=True, na=False) if q else all_true
    if op == "eq":
        return lower == q if q else as_str.str.strip() == ""
    if op == "ne":
        return lower != q if q else ~(as_str.str.strip() == "")
    if op == "startswith":
        return lower.str.startswith(q, na=False) if q else all_true
    if op == "endswith":
        return lower.str.endswith(q, na=False) if q else all_true
    if op == "regex":
        if not text_val.strip():
            return all_true
        try:
            return as_str.str.contains(text_val, regex=True, na=False)
        except re.error:
            return pd.Series(False, index=idx)
    if op == "in_list":
        if not text_val.strip():
            return all_true
        vals = {x.strip().lower() for x in text_val.split(",") if x.strip()}
        return lower.isin(vals)

    return all_true


def _numeric_mask(
    df: pd.DataFrame,
    col: str,
    op: str,
    text_val: str,
    between_lo: float | None,
    between_hi: float | None,
) -> pd.Series:
    idx = _idx(df)
    all_true = pd.Series(True, index=idx)
    num = pd.to_numeric(df[col], errors="coerce")

    if op == "num_empty":
        return num.isna()
    if op == "num_not_empty":
        return num.notna()

    if op == "between":
        part = pd.Series(True, index=idx)
        if between_lo is not None:
            part &= num >= between_lo
        if between_hi is not None:
            part &= num <= between_hi
        if between_lo is None and between_hi is None:
            return all_true
        return part & num.notna()

    if not text_val.strip():
        return all_true

    try:
        target = float(text_val.strip())
    except ValueError:
        return pd.Series(False, index=idx)

    if op == "num_eq":
        return num == target
    if op == "num_ne":
        return num != target
    if op == "num_lt":
        return num < target
    if op == "num_le":
        return num <= target
    if op == "num_gt":
        return num > target
    if op == "num_ge":
        return num >= target

    return all_true
