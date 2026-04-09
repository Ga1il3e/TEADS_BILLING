"""Mapping table and email mapping loaders.

The mapping table is a raw copy-paste from a spreadsheet (tab or multiple-space
separated). Expected columns (case-insensitive, order-independent):

    N° FACTURE  -> invoice_number
    GROUPE      -> groupe
    AGENCE      -> agency
    ANNONCEUR   -> client_name

Email mapping is a simple CSV with two columns:

    client_name,email
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from typing import Dict, List

import pandas as pd


# ---------------------------------------------------------------------------
# Header normalization
# ---------------------------------------------------------------------------

def _strip_accents(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _normalize_header(value: str) -> str:
    value = _strip_accents(value or "").strip().lower()
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    return value


HEADER_ALIASES: Dict[str, str] = {
    "n facture": "invoice_number",
    "no facture": "invoice_number",
    "num facture": "invoice_number",
    "numero facture": "invoice_number",
    "facture": "invoice_number",
    "invoice": "invoice_number",
    "invoice number": "invoice_number",
    "groupe": "groupe",
    "group": "groupe",
    "agence": "agency",
    "agency": "agency",
    "annonceur": "client_name",
    "client": "client_name",
    "client name": "client_name",
    "advertiser": "client_name",
}


def _map_headers(raw_headers: List[str]) -> List[str]:
    mapped: List[str] = []
    for header in raw_headers:
        key = _normalize_header(header)
        mapped.append(HEADER_ALIASES.get(key, key))
    return mapped


# ---------------------------------------------------------------------------
# Mapping table parsing
# ---------------------------------------------------------------------------

def parse_mapping_text(raw_text: str) -> pd.DataFrame:
    """Parse a raw copy-paste table into a normalized DataFrame.

    Returns columns: invoice_number, groupe, agency, client_name.
    Raises ValueError with a human-readable message when required columns are
    missing.
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("Mapping table is empty.")

    # Try tab first (Excel/Google Sheets paste), then fall back to multiple
    # spaces, then comma, then semicolon.
    delimiters = ["\t", ";", ","]
    lines = [line for line in raw_text.splitlines() if line.strip()]

    df: pd.DataFrame | None = None
    for delim in delimiters:
        if any(delim in line for line in lines):
            try:
                df = pd.read_csv(
                    io.StringIO(raw_text),
                    sep=delim,
                    dtype=str,
                    engine="python",
                    skip_blank_lines=True,
                )
                break
            except Exception:
                continue

    if df is None:
        # Last resort: split on runs of 2+ spaces
        rows = [re.split(r"\s{2,}", line.strip()) for line in lines]
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        df = pd.DataFrame(rows[1:], columns=rows[0])

    df.columns = _map_headers(list(df.columns))

    required = {"invoice_number", "groupe", "agency", "client_name"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            "Missing required columns in mapping table: "
            + ", ".join(sorted(missing))
            + f". Found columns: {list(df.columns)}"
        )

    df = df[list(required)].copy()
    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()

    df = df[df["invoice_number"] != ""]
    df = df.drop_duplicates(subset=["invoice_number"], keep="first")
    return df.reset_index(drop=True)


def mapping_to_dict(df: pd.DataFrame) -> Dict[str, Dict[str, str]]:
    """Convert a mapping DataFrame to a dict keyed by invoice_number."""
    result: Dict[str, Dict[str, str]] = {}
    for _, row in df.iterrows():
        result[row["invoice_number"]] = {
            "groupe": row["groupe"],
            "agency": row["agency"],
            "client_name": row["client_name"],
        }
    return result


# ---------------------------------------------------------------------------
# Email mapping
# ---------------------------------------------------------------------------

def parse_email_mapping_csv(raw_text: str) -> Dict[str, str]:
    """Parse CSV with columns ``client_name,email`` into a lookup dict.

    The lookup key is the normalized (stripped, upper-cased) client name so
    minor formatting differences in the mapping table do not break matching.
    """
    if not raw_text or not raw_text.strip():
        return {}

    reader = csv.reader(io.StringIO(raw_text))
    rows = [row for row in reader if row and any(cell.strip() for cell in row)]
    if not rows:
        return {}

    header = [cell.strip().lower() for cell in rows[0]]
    if "client_name" in header and "email" in header:
        name_idx = header.index("client_name")
        email_idx = header.index("email")
        data_rows = rows[1:]
    else:
        name_idx, email_idx = 0, 1
        data_rows = rows

    lookup: Dict[str, str] = {}
    for row in data_rows:
        if len(row) <= max(name_idx, email_idx):
            continue
        name = row[name_idx].strip()
        email = row[email_idx].strip()
        if name and email:
            lookup[_client_key(name)] = email
    return lookup


def _client_key(name: str) -> str:
    """Normalize a client name for email lookup."""
    return re.sub(r"\s+", " ", _strip_accents(name or "").strip().upper())


def lookup_email(email_map: Dict[str, str], client_name: str) -> str | None:
    return email_map.get(_client_key(client_name))
