"""Core processing: match invoices, rename files, group for sending."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .mapping import lookup_email


# Groups that must be sent as one email per invoice.
INDIVIDUAL_GROUPS = {"AUTRE", "DIRECT", "ADSERVING", "IG", "DSP"}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class InvoiceRecord:
    original_filename: str
    stored_path: str  # absolute path of the uploaded file on disk
    invoice_number: Optional[str] = None
    agency: Optional[str] = None
    client_name: Optional[str] = None
    groupe: Optional[str] = None
    email: Optional[str] = None
    new_filename: Optional[str] = None
    renamed_path: Optional[str] = None
    status: str = "ok"  # ok | missing_invoice | missing_mapping | missing_email
    error: Optional[str] = None

    @property
    def send_mode(self) -> str:
        if self.groupe and self.groupe.strip().upper() in INDIVIDUAL_GROUPS:
            return "individual"
        if self.groupe:
            return "bulk"
        return "unknown"


@dataclass
class EmailGroup:
    mode: str  # "individual" or "bulk"
    groupe: str
    client_name: str
    recipient: str
    invoices: List[InvoiceRecord] = field(default_factory=list)

    @property
    def subject(self) -> str:
        if self.mode == "individual":
            inv = self.invoices[0].invoice_number if self.invoices else ""
            return f"New invoice for your review and approval: {inv}"
        return f"New invoice for your review and approval: {self.groupe}"

    @property
    def body(self) -> str:
        if self.mode == "individual":
            inv = self.invoices[0].invoice_number if self.invoices else ""
            return (
                "Hi Team,\n\n"
                "I hope you're doing well.\n\n"
                f"Please find attached invoice {inv} for your review and "
                "processing.\n\n"
                "Thank you.\n\n"
                "Regards,"
            )
        return (
            "Hi Team,\n\n"
            "I hope you're doing well.\n\n"
            "Please find attached invoices for your review and processing.\n\n"
            "Thank you.\n\n"
            "Regards,"
        )

    @property
    def attachment_count(self) -> int:
        return len(self.invoices)


# ---------------------------------------------------------------------------
# Filename sanitation
# ---------------------------------------------------------------------------

_ILLEGAL_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _clean_for_filename(value: str) -> str:
    value = (value or "").strip()
    value = _ILLEGAL_FILENAME_CHARS.sub(" ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def build_new_filename(invoice_number: str, agency: str, client_name: str) -> str:
    """Return the new filename: ``InvoiceNumber Agency ClientName.pdf``.

    Note: groupe is deliberately NOT included in the filename.
    """
    parts = [
        _clean_for_filename(invoice_number),
        _clean_for_filename(agency),
        _clean_for_filename(client_name),
    ]
    stem = " ".join(p for p in parts if p)
    return f"{stem}.pdf"


# ---------------------------------------------------------------------------
# Matching & renaming
# ---------------------------------------------------------------------------

def match_and_rename(
    records: List[InvoiceRecord],
    invoice_map: Dict[str, Dict[str, str]],
    email_map: Dict[str, str],
    renamed_dir: str,
) -> List[InvoiceRecord]:
    """Match each record against the mapping, rename the file, attach email.

    Mutates the ``InvoiceRecord`` objects in place and also returns the list
    for convenience.
    """
    os.makedirs(renamed_dir, exist_ok=True)

    for rec in records:
        if not rec.invoice_number:
            rec.status = "missing_invoice"
            rec.error = "Could not extract invoice number (TFR\\d{6,}) from PDF."
            continue

        info = invoice_map.get(rec.invoice_number)
        if not info:
            rec.status = "missing_mapping"
            rec.error = (
                f"Invoice {rec.invoice_number} not found in mapping table."
            )
            continue

        rec.agency = info.get("agency", "")
        rec.client_name = info.get("client_name", "")
        rec.groupe = info.get("groupe", "")

        rec.new_filename = build_new_filename(
            rec.invoice_number, rec.agency, rec.client_name
        )
        rec.renamed_path = os.path.join(renamed_dir, rec.new_filename)
        try:
            shutil.copyfile(rec.stored_path, rec.renamed_path)
        except Exception as exc:  # noqa: BLE001
            rec.error = f"Could not write renamed file: {exc}"

        email = lookup_email(email_map, rec.client_name)
        if email:
            rec.email = email
            rec.status = "ok"
        else:
            rec.status = "missing_email"
            rec.error = (
                f"No email mapping found for client '{rec.client_name}'."
            )

    return records


# ---------------------------------------------------------------------------
# Grouping for sending
# ---------------------------------------------------------------------------

def build_email_groups(records: List[InvoiceRecord]) -> List[EmailGroup]:
    """Group ``records`` by sending strategy.

    - Individual groups (AUTRE, DIRECT, ADSERVING, IG, DSP): one email per
      invoice.
    - Everything else: bulk group keyed by ``(client_name, email, groupe)``.

    Only records with status=="ok" (valid mapping + email) are grouped.
    """
    groups: List[EmailGroup] = []
    bulk_index: Dict[tuple, EmailGroup] = {}

    for rec in records:
        if rec.status != "ok" or not rec.email:
            continue

        groupe_upper = (rec.groupe or "").strip().upper()
        if groupe_upper in INDIVIDUAL_GROUPS:
            groups.append(
                EmailGroup(
                    mode="individual",
                    groupe=groupe_upper,
                    client_name=rec.client_name or "",
                    recipient=rec.email,
                    invoices=[rec],
                )
            )
        else:
            key = (rec.client_name or "", rec.email, groupe_upper)
            group = bulk_index.get(key)
            if group is None:
                group = EmailGroup(
                    mode="bulk",
                    groupe=groupe_upper,
                    client_name=rec.client_name or "",
                    recipient=rec.email,
                )
                bulk_index[key] = group
                groups.append(group)
            group.invoices.append(rec)

    return groups
