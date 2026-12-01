"""Runtime configuration. Everything is overridable via environment variables prefixed LEDGERLENS_.

Budget guard-rails are defaults here: Gemini Flash for every agent, LLM response cache on, Cloud Run scale-to-zero.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEDGERLENS_", env_file=(REPO_ROOT / ".env", ".env"), extra="ignore")

    app_name: str = "ledgerlens"
    env: str = "dev"
    log_level: str = "INFO"

    # --- storage -----------------------------------------------------------
    storage: Literal["local", "gcp"] = "local"
    local_data_dir: Path = REPO_ROOT / "data" / "runtime"
    gcp_project: Optional[str] = Field(default=None, validation_alias=AliasChoices("LEDGERLENS_GCP_PROJECT", "GOOGLE_CLOUD_PROJECT"))
    gcs_bucket: Optional[str] = None
    firestore_database: str = "(default)"
    firestore_prefix: str = "ledgerlens"

    # --- LLM ---------------------------------------------------------------
    # auto: live when an API key is present, otherwise mock. cache_only: never call Gemini (demo safety).
    llm_mode: Literal["auto", "live", "cache_only", "mock"] = "auto"
    google_api_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("GOOGLE_API_KEY", "GEMINI_API_KEY", "LEDGERLENS_GOOGLE_API_KEY"),
    )
    use_vertexai: bool = Field(default=False, validation_alias=AliasChoices("GOOGLE_GENAI_USE_VERTEXAI", "LEDGERLENS_USE_VERTEXAI"))
    vertex_location: str = Field(default="global", validation_alias=AliasChoices("GOOGLE_CLOUD_LOCATION", "LEDGERLENS_VERTEX_LOCATION"))
    # Budget default: Flash everywhere. Set LEDGERLENS_MODEL_PRO=gemini-3.1-pro-preview to upgrade the heavy agents.
    model_flash: str = "gemini-3.8-flash"
    model_pro: str = "gemini-3.8-flash"
    temperature: float = 0.0
    thinking_level: Literal["minimal", "low", "medium", "high"] = "low"
    media_resolution: Literal["low", "medium", "high"] = "medium"
    llm_cache_enabled: bool = True
    llm_concurrency: int = 3
    llm_timeout_seconds: int = 180
    llm_max_retries: int = 2
    # Hard stop: refuse to spend more than this in one process lifetime (USD).
    budget_cap_usd: float = 5.0  # total across restarts and instances (persisted in the repository)
    provider_limit_cooldown_s: int = 3600  # after Gemini reports the key's credits/quota exhausted
    # In cache_only mode these agents may still call Gemini on a cache miss. The Explainer's letter depends on each
    # reviewer's own signed decision, so it can never be pre-cached; it is one short Flash call per letter.
    live_agents_in_cache_only: str = "explainer"

    # --- documents ---------------------------------------------------------
    max_upload_mb: int = 20
    max_pages_per_document: int = 30  # bounds live Gemini cost per upload
    max_documents_per_case: int = 40
    page_render_dpi: int = 110
    llm_page_max_width: int = 1200
    synth_dir: Path = REPO_ROOT / "data" / "synth"
    # Gemini responses from the recorded live run, shipped with the repo so a checkout without an API key replays the
    # real results (cache_only) instead of falling back to the answer-key mock.
    bundled_cache_dir: Path = REPO_ROOT / "data" / "llm_cache"
    # Off by default: each browser seeds its own demo copies on demand, so a cold start does not wait on seeding.
    demo_seed_on_startup: bool = False

    # --- privacy: Sensitive Data Protection (DLP) ---------------------------
    # off: no scanning. local: regex detectors only (offline, tests). gcp: Cloud DLP image inspection + local rules.
    privacy_provider: Literal["off", "local", "gcp"] = "local"
    dlp_location: str = "asia-southeast1"
    # Real uploads always reach Gemini and Document AI redacted. Demo cases are synthetic (no real person behind any
    # number) and their recorded Gemini replay was made on the original pages, so by default they are scanned and shown
    # redacted in the UI, but the models get the original pages. Set True to send redacted pages for demo cases too.
    redact_demo_cases_for_llm: bool = False
    # Secret for stable account tokens (HMAC). Set from Secret Manager in production.
    token_secret: Optional[str] = None

    # --- second reader: Document AI ----------------------------------------
    # off: only the PDF text layer cross-checks born-digital statements. gcp: Document AI OCR reads every image page.
    docai_provider: Literal["off", "gcp"] = "off"
    docai_location: str = "us"
    docai_processor_id: Optional[str] = None
    docai_min_confidence: float = 0.80
    quality_threshold: float = 0.55  # page quality score below this => hard page (high-resolution re-read)
    reread_on_disagreement: bool = True

    # --- model safety: Model Armor -------------------------------------------
    model_armor_provider: Literal["off", "local", "gcp"] = "local"
    model_armor_location: str = "asia-southeast1"
    model_armor_template: str = "ledgerlens-default"

    # --- identity: Identity Platform ------------------------------------------
    # workspace: per-browser workspace header (public demo, no login). identity_platform: Firebase/Identity Platform
    # ID token with custom claims {role, lender}; the API checks both on every request.
    auth_mode: Literal["workspace", "identity_platform"] = "workspace"
    identity_api_key: Optional[str] = None  # web API key of the Identity Platform project (public by design)
    demo_login_enabled: bool = True  # one-click demo identities (custom tokens) for judges
    # Email/password accounts; turn on only once the Email provider is enabled in Identity Platform.
    email_login_enabled: bool = False
    media_token_ttl_s: int = 3600

    # --- markets / compliance ----------------------------------------------
    default_market: str = "SG"
    rate_limit_per_minute: int = 30  # live-AI and upload requests per client per minute

    # --- api ---------------------------------------------------------------
    cors_origins: list[str] = ["*"]
    static_dir: Optional[Path] = None  # built frontend (dist) to serve at /
    admin_token: Optional[str] = None  # if set, POST /api/demo/seed requires X-Admin-Token

    @property
    def resolved_llm_mode(self) -> Literal["live", "cache_only", "mock"]:
        if self.llm_mode == "auto":
            if self.google_api_key or self.use_vertexai:
                return "live"
            return "cache_only" if self.has_bundled_cache else "mock"
        return self.llm_mode

    @property
    def has_bundled_cache(self) -> bool:
        d = self.bundled_cache_dir
        return bool(d) and d.is_dir() and any(d.glob("*.json"))

    def export_genai_env(self) -> None:
        """ADK's Gemini wrapper reads credentials from the process environment."""
        if self.google_api_key:
            os.environ.setdefault("GOOGLE_API_KEY", self.google_api_key)
        if self.use_vertexai:
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
            if self.gcp_project:
                os.environ.setdefault("GOOGLE_CLOUD_PROJECT", self.gcp_project)
            os.environ.setdefault("GOOGLE_CLOUD_LOCATION", self.vertex_location)
        else:
            os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.export_genai_env()
    return s
