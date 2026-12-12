from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./jansahayak_dev.db"
    cors_origins: str = "http://localhost:5173"

    vector_backend: str = "none"  # "none" | "chroma"
    vector_store_path: str = "../data/vector_index"

    llm_provider: str = "gemini"
    llm_api_key: str = ""
    llm_model: str = ""
    embedding_model: str = ""

    # Rate limits are per process (see app/core/limits.py). TRUSTED_PROXIES = how many reverse
    # proxies you run in front of the app; leave 0 unless X-Forwarded-For comes from your own proxy.
    rate_limit_enabled: bool = True
    trusted_proxies: int = 0
    # Shared counters for several workers/servers, e.g. redis://localhost:6379/0. Empty = per process.
    rate_limit_redis_url: str = ""
    request_timeout_s: float = 60.0
    llm_timeout_s: float = 30.0

    session_hours: int = 8
    # 32 random bytes, urlsafe base64. Encrypts authenticator secrets. Losing it means every
    # two-factor setup must be reset, so keep it in the secret manager with backups.
    mfa_encryption_key: str = ""
    upload_max_mb: int = 10
    # Read scanned pages with Tesseract (install it with the eng, hin and mar language data).
    # Where changed official documents are saved for staff to register as a new version.
    source_watch_dir: str = "../data/raw/changed"
    ocr_enabled: bool = False
    ocr_languages: str = "eng+hin+mar"
    # Folder with the .traineddata files; empty = use the installed Tesseract's own tessdata.
    ocr_tessdata_dir: str = ""
    # The Tesseract program; empty = find it on PATH or in C:\\Program Files\\Tesseract-OCR.
    ocr_tesseract_cmd: str = ""

    # Email, used for password reset links. "none" turns reset-by-email off; "console" logs the
    # message instead of sending it (development only); "smtp" sends through the server below.
    email_backend: str = "none"
    email_from: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = "starttls"  # "starttls" | "ssl" | "none" (only for a relay on localhost)
    smtp_username: str = ""
    smtp_password: str = ""
    # Where staff open the app; reset links are built from this, never from the request's Host header.
    public_base_url: str = "http://localhost:5173"
    password_reset_minutes: int = 30

    # Sign-in through an OpenID Connect identity provider (a department or state SSO).
    # Only people who already have an active staff account here can sign in this way.
    oidc_issuer: str = ""  # e.g. https://sso.example.gov.in/realms/staff
    oidc_client_id: str = ""
    oidc_client_secret: str = ""  # empty for a public client (PKCE only)
    oidc_scopes: str = "openid email profile"
    oidc_button_label: str = "Sign in with your department account"
    # Skip this app's own two-factor check when the provider says it used multi-factor (amr claim).
    oidc_trust_idp_mfa: bool = False
    password_login_enabled: bool = True

    # Opt-in browser alerts when a scheme's reviewed information changes (Web Push).
    # Make keys with scripts/make_vapid_keys.py. Both empty = alerts are off.
    vapid_private_key: str = ""
    vapid_subject: str = ""  # mailto: or https: contact the push services can reach
    # Push services we will send to. Endpoints come from browsers, so anything else is refused.
    push_allowed_hosts: str = (
        "fcm.googleapis.com,updates.push.services.mozilla.com,.push.services.mozilla.com,"
        ".notify.windows.com,web.push.apple.com,.push.apple.com"
    )

    # Retrieval tuning
    retrieval_top_k: int = 6
    retrieval_candidates: int = 20

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def alerts_enabled(self) -> bool:
        return bool(self.vapid_private_key and self.vapid_subject)

    @property
    def push_allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.push_allowed_hosts.split(",") if h.strip()]

    @property
    def secure_cookies(self) -> bool:
        """Cookies are Secure (HTTPS-only) everywhere except local development."""
        return self.app_env != "development"

    @property
    def password_reset_enabled(self) -> bool:
        if self.app_env != "development" and not self.public_base_url.startswith("https://"):
            return False  # links must not travel over plain HTTP outside development
        if self.email_backend == "console":
            return self.app_env == "development"
        if self.email_backend == "smtp":
            return bool(self.smtp_host and self.email_from)
        return False

    @property
    def oidc_enabled(self) -> bool:
        if not (self.oidc_issuer and self.oidc_client_id):
            return False
        return self.app_env == "development" or self.oidc_issuer.startswith("https://")

    @property
    def oidc_redirect_uri(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/api/v1/auth/oidc/callback"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key and self.llm_model and not self.llm_model.startswith("replace"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
