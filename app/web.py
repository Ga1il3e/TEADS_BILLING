"""Flask application for the invoice automation tool."""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from dataclasses import asdict
from typing import Dict, List

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.utils import secure_filename

from .emailer import send_groups
from .mapping import (
    mapping_to_dict,
    parse_email_mapping_csv,
    parse_mapping_text,
)
from .pdf_utils import extract_invoice_number
from .processor import (
    InvoiceRecord,
    build_email_groups,
    match_and_rename,
)


ALLOWED_PDF_EXTENSIONS = {".pdf"}


def _session_workdir(app: Flask, session_id: str) -> str:
    base = app.config["WORK_ROOT"]
    path = os.path.join(base, session_id)
    os.makedirs(path, exist_ok=True)
    return path


def _get_or_create_session_id() -> str:
    sid = session.get("sid")
    if not sid:
        sid = uuid.uuid4().hex
        session["sid"] = sid
    return sid


def create_app() -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = os.environ.get("FLASK_SECRET", "change-me-in-prod")
    app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB
    app.config["WORK_ROOT"] = os.environ.get(
        "INVOICE_WORK_ROOT", os.path.join(tempfile.gettempdir(), "teads_billing")
    )
    os.makedirs(app.config["WORK_ROOT"], exist_ok=True)

    # In-memory job store: { session_id: {"records": [...], "groups": [...]} }
    app.extensions["invoice_jobs"] = {}

    @app.route("/", methods=["GET"])
    def index():
        return render_template("index.html")

    @app.route("/process", methods=["POST"])
    def process():
        sid = _get_or_create_session_id()
        workdir = _session_workdir(app, sid)

        # Reset any previous run
        for sub in ("uploads", "renamed", "outbox"):
            p = os.path.join(workdir, sub)
            if os.path.exists(p):
                shutil.rmtree(p)
        upload_dir = os.path.join(workdir, "uploads")
        renamed_dir = os.path.join(workdir, "renamed")
        os.makedirs(upload_dir, exist_ok=True)
        os.makedirs(renamed_dir, exist_ok=True)

        # 1. Mapping table
        mapping_text = (request.form.get("mapping_text") or "").strip()
        mapping_file = request.files.get("mapping_file")
        if (not mapping_text) and mapping_file and mapping_file.filename:
            mapping_text = mapping_file.read().decode("utf-8", errors="replace")

        if not mapping_text:
            flash("Please paste or upload a mapping table.", "error")
            return redirect(url_for("index"))

        try:
            mapping_df = parse_mapping_text(mapping_text)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("index"))
        invoice_map = mapping_to_dict(mapping_df)

        # 2. Email mapping
        email_text = (request.form.get("email_text") or "").strip()
        email_file = request.files.get("email_file")
        if (not email_text) and email_file and email_file.filename:
            email_text = email_file.read().decode("utf-8", errors="replace")
        email_map = parse_email_mapping_csv(email_text) if email_text else {}

        # 3. PDFs
        pdf_files = request.files.getlist("pdf_files")
        pdf_files = [f for f in pdf_files if f and f.filename]
        if not pdf_files:
            flash("Please upload at least one PDF.", "error")
            return redirect(url_for("index"))

        records: List[InvoiceRecord] = []
        for f in pdf_files:
            filename = secure_filename(f.filename)
            ext = os.path.splitext(filename)[1].lower()
            if ext not in ALLOWED_PDF_EXTENSIONS:
                continue
            stored_path = os.path.join(upload_dir, filename)
            # Avoid collisions
            counter = 1
            base, ext_ = os.path.splitext(filename)
            while os.path.exists(stored_path):
                stored_path = os.path.join(
                    upload_dir, f"{base}_{counter}{ext_}"
                )
                counter += 1
            f.save(stored_path)

            invoice_number = extract_invoice_number(stored_path)
            records.append(
                InvoiceRecord(
                    original_filename=f.filename,
                    stored_path=stored_path,
                    invoice_number=invoice_number,
                )
            )

        match_and_rename(records, invoice_map, email_map, renamed_dir)
        groups = build_email_groups(records)

        app.extensions["invoice_jobs"][sid] = {
            "records": records,
            "groups": groups,
            "workdir": workdir,
        }
        return redirect(url_for("preview"))

    @app.route("/preview", methods=["GET"])
    def preview():
        sid = session.get("sid")
        job = app.extensions["invoice_jobs"].get(sid) if sid else None
        if not job:
            flash("No active job. Please upload files first.", "error")
            return redirect(url_for("index"))

        records = job["records"]
        groups = job["groups"]

        blocked = any(
            r.status in {"missing_invoice", "missing_mapping", "missing_email"}
            for r in records
        )
        missing_emails = any(r.status == "missing_email" for r in records)

        return render_template(
            "preview.html",
            records=records,
            groups=groups,
            blocked=blocked,
            missing_emails=missing_emails,
        )

    @app.route("/download/<path:filename>")
    def download(filename: str):
        sid = session.get("sid")
        job = app.extensions["invoice_jobs"].get(sid) if sid else None
        if not job:
            abort(404)
        renamed_dir = os.path.join(job["workdir"], "renamed")
        return send_from_directory(renamed_dir, filename, as_attachment=True)

    @app.route("/send", methods=["POST"])
    def send():
        sid = session.get("sid")
        job = app.extensions["invoice_jobs"].get(sid) if sid else None
        if not job:
            flash("No active job. Please upload files first.", "error")
            return redirect(url_for("index"))

        records = job["records"]
        if any(r.status == "missing_email" for r in records):
            flash(
                "Cannot send: at least one invoice has no email mapping. "
                "Please fix the email mapping and try again.",
                "error",
            )
            return redirect(url_for("preview"))

        mode = request.form.get("send_mode", "dry_run")
        outbox = os.path.join(job["workdir"], "outbox")
        results = send_groups(job["groups"], mode=mode, output_dir=outbox)
        return render_template(
            "sent.html", results=results, mode=mode, outbox=outbox
        )

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=True)
