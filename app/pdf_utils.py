"""PDF utilities: extract invoice numbers from PDF files.

The invoice number pattern used by Teads:
    TFR followed by 6 or more digits, e.g. TFR000024906
"""

from __future__ import annotations

import re
from typing import Optional

import pdfplumber


INVOICE_REGEX = re.compile(r"TFR\d{6,}")


def extract_invoice_number(pdf_path: str) -> Optional[str]:
    """Return the first invoice number found in a PDF, or None if not found.

    Scans every page and returns the first match of the regex ``TFR\\d{6,}``.
    """
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                match = INVOICE_REGEX.search(text)
                if match:
                    return match.group(0)
    except Exception:
        return None
    return None
