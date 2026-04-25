"""
Central configuration. All modules import Config, make_client(), load_semantic_layer() from here.
No other module reads os.environ directly.

Credential resolution order (first match wins):
  1. GCP_SA_* env vars  →  build Credentials in-memory (preferred, no file needed)
  2. GOOGLE_APPLICATION_CREDENTIALS env var  →  load from that file path
  3. service-account.json in project root  →  load from default path
  4. Application Default Credentials (gcloud auth, workload identity)
"""
import hashlib
import os
import pathlib
import sys
from dataclasses import dataclass, field
from typing import Any

import yaml
from dotenv import load_dotenv
from google import genai
from google.oauth2 import service_account

PROJECT_ROOT = pathlib.Path(__file__).parent.resolve()

_VERTEX_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


@dataclass
class Config:
    db_path: str
    cache_db_path: str
    semantic_layer_path: str
    max_history_turns: int
    max_retries: int
    flash_model: str
    pro_model: str
    project: str
    location: str
    credentials: Any = field(default=None, repr=False)  # google.oauth2.credentials.Credentials


# ---------------------------------------------------------------------------
# Credential helpers
# ---------------------------------------------------------------------------

def _credentials_from_env() -> Any | None:
    """
    Build SA credentials entirely from GCP_SA_* env vars.
    Returns None if the required vars (private key + client email) are absent.
    The private key must be stored with literal \\n sequences; we unescape them here.
    """
    private_key = os.environ.get("GCP_SA_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    client_email = os.environ.get("GCP_SA_CLIENT_EMAIL", "").strip()

    if not private_key or not client_email:
        return None

    sa_info = {
        "type": "service_account",
        "project_id": os.environ.get("GCP_SA_PROJECT_ID", ""),
        "private_key_id": os.environ.get("GCP_SA_PRIVATE_KEY_ID", ""),
        "private_key": private_key,
        "client_email": client_email,
        "client_id": os.environ.get("GCP_SA_CLIENT_ID", ""),
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_x509_cert_url": os.environ.get("GCP_SA_CLIENT_X509_CERT_URL", ""),
        "universe_domain": "googleapis.com",
    }
    return service_account.Credentials.from_service_account_info(
        sa_info, scopes=_VERTEX_SCOPES
    )


def _credentials_from_file() -> Any | None:
    """
    Load SA credentials from a JSON file.
    Checks GOOGLE_APPLICATION_CREDENTIALS first, then project root default.
    Returns None if no file is found (falls through to ADC).
    """
    explicit = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if explicit:
        path = pathlib.Path(explicit)
        if not path.exists():
            sys.exit(f"ERROR: GOOGLE_APPLICATION_CREDENTIALS points to missing file: {path}")
        return service_account.Credentials.from_service_account_file(
            str(path), scopes=_VERTEX_SCOPES
        )

    default = PROJECT_ROOT / "service-account.json"
    if default.exists():
        return service_account.Credentials.from_service_account_file(
            str(default), scopes=_VERTEX_SCOPES
        )

    return None  # will fall through to ADC inside genai.Client


def _resolve_credentials() -> Any | None:
    """Priority: env vars → SA file → None (ADC)."""
    creds = _credentials_from_env()
    if creds is not None:
        return creds
    return _credentials_from_file()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def load_config() -> "Config":
    env_path = PROJECT_ROOT / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if not project:
        sys.exit(
            "ERROR: GOOGLE_CLOUD_PROJECT is not set. Add it to .env or export it."
        )

    db_path = os.environ.get("DB_PATH", str(PROJECT_ROOT / "cashflo_sample.db"))
    if not pathlib.Path(db_path).exists():
        sys.exit(f"ERROR: Database not found at {db_path}.")

    credentials = _resolve_credentials()

    return Config(
        db_path=db_path,
        cache_db_path=os.environ.get("CACHE_DB_PATH", str(PROJECT_ROOT / "cache.db")),
        semantic_layer_path=os.environ.get(
            "SEMANTIC_LAYER_PATH", str(PROJECT_ROOT / "semantic_layer.yaml")
        ),
        max_history_turns=int(os.environ.get("MAX_HISTORY_TURNS", "10")),
        max_retries=int(os.environ.get("MAX_RETRIES", "3")),
        flash_model=os.environ.get("FLASH_MODEL", "gemini-2.5-flash"),
        pro_model=os.environ.get("PRO_MODEL", "gemini-2.5-pro"),
        project=project,
        location=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
        credentials=credentials,
    )


def make_client(config: "Config") -> genai.Client:
    """One client per process. Passes credentials directly — no env var side effects."""
    return genai.Client(
        vertexai=True,
        project=config.project,
        location=config.location,
        credentials=config.credentials,  # None → SDK falls back to ADC
    )


def load_semantic_layer(path: str) -> dict:
    with open(path, "rb") as f:
        raw = f.read()
    data = yaml.safe_load(raw)
    # schema_version drives cache invalidation — computed from file content, never stored in YAML
    data["schema_version"] = hashlib.sha256(raw).hexdigest()[:16]
    return data
