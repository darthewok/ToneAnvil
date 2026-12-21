"""Configuration and path management for ToneAnvil."""

from __future__ import annotations

import os
from pathlib import Path

APP_VERSION = "1.0.0"

# Paths rooted inside `ToneAnvil/`
BACKEND_DIR = Path(__file__).resolve().parent.parent
APP_ROOT = BACKEND_DIR.parent
WORKSPACE_ROOT = APP_ROOT.parent

DATA_DIR = Path(os.environ.get("TONEANVIL_DATA_DIR", str(APP_ROOT / "data")))
EXPORTS_DIR = Path(os.environ.get("TONEANVIL_EXPORTS_DIR", str(APP_ROOT / "exports")))
TMP_DIR = Path(os.environ.get("TONEANVIL_TMP_DIR", str(APP_ROOT / "tmp")))
FRONTEND_DIST_DIR = Path(
    os.environ.get("TONEANVIL_FRONTEND_DIST", str(APP_ROOT / "frontend" / "dist"))
)
DB_PATH = Path(os.environ.get("TONEANVIL_DB_PATH", str(DATA_DIR / "toneanvil.db")))

# Server defaults
SERVER_HOST = os.environ.get("TONEANVIL_HOST", "127.0.0.1")
SERVER_PORT = int(os.environ.get("TONEANVIL_PORT", "4210"))

# Local audio engines
ACE_BASE_URL = os.environ.get("TONEANVIL_ACE_URL", "http://127.0.0.1:23765")
ACE_REPO_DIR = Path(
    os.environ.get("TONEANVIL_ACE_REPO", str(WORKSPACE_ROOT / "ACE-Music-V1-Flash-main"))
)

DEFAULT_TARGET_LUFS = -16.0
DEFAULT_CROSSFADE_SEC = 2.0


def ensure_directories() -> None:
    """Create runtime directories if they do not exist."""
    for directory in (DATA_DIR, EXPORTS_DIR, TMP_DIR, DATA_DIR / "projects"):
        directory.mkdir(parents=True, exist_ok=True)


def project_data_dir(project_id: str) -> Path:
    """Return the per-project storage directory for raw/processed takes."""
    path = DATA_DIR / "projects" / project_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_project_export_dir(project_slug: str) -> Path:
    """Return the default dedicated local deliverables directory for a project."""
    return EXPORTS_DIR / project_slug
