"""Production WSGI server entry point using Waitress (Windows-compatible).

Usage:
    python run_production.py              # Default: 0.0.0.0:8501
    FLASK_PORT=9000 python run_production.py  # Custom port
"""
import os
from dashboard.app import app

if __name__ == "__main__":
    port = int(os.environ.get("FLASK_PORT", 8501))
    env = os.environ.get("FLASK_ENV", "production")

    print(f"Starting production server on port {port} ({env})")

    try:
        from waitress import serve

        serve(
            app,
            host="0.0.0.0",
            port=port,
            threads=4,
            url_prefix="",
        )
    except ImportError:
        print("Waitress not installed. Install with: pip install waitress")
        print("Falling back to Flask development server (NOT for production)")
        app.run(host="0.0.0.0", port=port, debug=False)
