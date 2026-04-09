"""Entrypoint for running the Flask app.

Usage:
    python run.py
    # then open http://127.0.0.1:5000 in your browser

Environment variables:
    PORT               Port to bind (default 5000)
    FLASK_SECRET       Flask session secret
    INVOICE_WORK_ROOT  Directory for uploaded / renamed files
    SMTP_HOST          SMTP server (required only for real sending)
    SMTP_PORT          SMTP port (default 587)
    SMTP_USER          SMTP username
    SMTP_PASSWORD      SMTP password
    SMTP_FROM          From address (default billing@teads.local)
    SMTP_USE_TLS       "1" to enable STARTTLS (default "1")
"""

import os

from app.web import create_app


if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
