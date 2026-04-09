# Teads Invoice Automation

A small Flask tool that helps the billing team:

1. extract invoice numbers from PDF invoices,
2. match them with a pasted mapping table,
3. rename the PDF files using a strict convention, and
4. draft / send invoice emails with group-driven logic.

## Filename convention

Renamed PDFs always follow this pattern:

```
InvoiceNumber Agency ClientName.pdf
```

Example:

```
TFR000024906 WPP MEDIA FRANCE ALLIANZ IARD.pdf
```

> The `GROUPE` value is **never** part of the filename — it only controls
> how emails are grouped and sent.

## Sending strategy

`individual_groups = ["AUTRE", "DIRECT", "ADSERVING", "IG", "DSP"]`

* **Individual groups** → one email per invoice.
* **Everything else** → bulk email, grouped by
  `(client_name, email, groupe)`. Different groups and clients are never
  mixed in the same email.

## Email templates

**Individual**

```
Subject: New invoice for your review and approval: [Invoice Number]

Hi Team,

I hope you're doing well.

Please find attached invoice [Invoice Number] for your review and processing.

Thank you.

Regards,
```

**Bulk**

```
Subject: New invoice for your review and approval: [GROUPE]

Hi Team,

I hope you're doing well.

Please find attached invoices for your review and processing.

Thank you.

Regards,
```

## Running locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Then open <http://127.0.0.1:5000>.

### Using the UI

1. **Upload PDFs** — select one or more invoice PDFs.
2. **Mapping table** — paste a table copied from Excel / Google Sheets, or
   upload a CSV/TSV. Required columns:
   `N° FACTURE`, `GROUPE`, `AGENCE`, `ANNONCEUR`.
3. **Email mapping** — CSV with `client_name,email`.
4. Click **Process invoices** and review the preview.
5. In the preview you can see, per invoice: the invoice number, agency,
   client, groupe (for internal visibility only) and the send mode.
6. Each email is previewed with its recipient, list of invoices and
   attachment count.
7. Click **Send**:
   * **Dry run** (default) writes each email as an `.eml` file in the
     outbox directory — nothing leaves the machine.
   * **SMTP** sends real emails (requires `SMTP_*` environment variables).

### Error handling

| Problem | Handling |
|---|---|
| Invoice number not found in PDF | Row flagged `missing_invoice`. |
| No mapping row for the invoice | Row flagged `missing_mapping`; edit the mapping and reprocess. |
| No email for the client | Row flagged `missing_email`; **sending is blocked** until fixed. |

## SMTP configuration

Set the following environment variables before starting the app to send
through a real SMTP server:

| Variable | Default | Notes |
|---|---|---|
| `SMTP_HOST` | *(required)* | e.g. `smtp.gmail.com` |
| `SMTP_PORT` | `587` | |
| `SMTP_USER` | — | |
| `SMTP_PASSWORD` | — | |
| `SMTP_FROM` | `billing@teads.local` | |
| `SMTP_USE_TLS` | `1` | Set to `0` to disable STARTTLS |

## Project layout

```
app/
  __init__.py
  web.py          # Flask routes
  pdf_utils.py    # pdfplumber invoice extraction
  mapping.py      # mapping + email CSV parsing
  processor.py    # matching, renaming, grouping
  emailer.py      # dry-run + SMTP sending
  templates/      # Jinja2 templates
  static/         # CSS
run.py            # entrypoint
requirements.txt
```
