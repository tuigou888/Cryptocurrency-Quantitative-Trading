"""Compatibility entry point that sends browser visits to the Vue frontend."""

import os

from flask import Blueprint, redirect, request

bp = Blueprint("pages", __name__)

DEFAULT_FRONTEND_URL = "http://localhost:3000"


@bp.route("/")
def index():
    frontend_url = os.getenv("FRONTEND_URL", DEFAULT_FRONTEND_URL).rstrip("/")
    path = request.full_path.rstrip("?")
    return redirect(frontend_url + path)
