"""Email sender.

Two modes are supported:

* ``dry_run`` (default) — writes each email as an ``.eml`` file in an output
  directory. This lets non-technical users preview the exact messages that
  would be sent without configuring SMTP.
* ``smtp`` — sends through an SMTP server configured via environment
  variables: ``SMTP_HOST``, ``SMTP_PORT``, ``SMTP_USER``, ``SMTP_PASSWORD``,
  ``SMTP_FROM``, ``SMTP_USE_TLS`` (``1`` / ``0``).
"""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import List

from .processor import EmailGroup


def _build_message(group: EmailGroup, sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = group.subject
    msg["From"] = sender
    msg["To"] = group.recipient
    msg.set_content(group.body)

    for rec in group.invoices:
        if not rec.renamed_path or not os.path.exists(rec.renamed_path):
            continue
        with open(rec.renamed_path, "rb") as f:
            data = f.read()
        msg.add_attachment(
            data,
            maintype="application",
            subtype="pdf",
            filename=rec.new_filename or os.path.basename(rec.renamed_path),
        )
    return msg


def send_groups(
    groups: List[EmailGroup],
    mode: str = "dry_run",
    output_dir: str | None = None,
) -> List[dict]:
    """Send or stage each email group. Returns a list of per-group results."""
    results: List[dict] = []
    sender = os.environ.get("SMTP_FROM", "billing@teads.local")

    if mode == "dry_run":
        out = output_dir or "outbox"
        os.makedirs(out, exist_ok=True)
        for idx, group in enumerate(groups, start=1):
            msg = _build_message(group, sender)
            safe_recipient = group.recipient.replace("@", "_at_")
            path = os.path.join(out, f"{idx:03d}_{safe_recipient}.eml")
            with open(path, "wb") as f:
                f.write(bytes(msg))
            results.append(
                {
                    "recipient": group.recipient,
                    "subject": group.subject,
                    "status": "staged",
                    "path": path,
                }
            )
        return results

    if mode == "smtp":
        host = os.environ.get("SMTP_HOST")
        port = int(os.environ.get("SMTP_PORT", "587"))
        user = os.environ.get("SMTP_USER")
        password = os.environ.get("SMTP_PASSWORD")
        use_tls = os.environ.get("SMTP_USE_TLS", "1") == "1"
        if not host:
            raise RuntimeError(
                "SMTP_HOST is not configured. Set SMTP_* environment "
                "variables or use dry_run mode."
            )

        with smtplib.SMTP(host, port) as server:
            if use_tls:
                server.starttls()
            if user and password:
                server.login(user, password)
            for group in groups:
                msg = _build_message(group, sender)
                try:
                    server.send_message(msg)
                    results.append(
                        {
                            "recipient": group.recipient,
                            "subject": group.subject,
                            "status": "sent",
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    results.append(
                        {
                            "recipient": group.recipient,
                            "subject": group.subject,
                            "status": "failed",
                            "error": str(exc),
                        }
                    )
        return results

    raise ValueError(f"Unknown send mode: {mode}")
