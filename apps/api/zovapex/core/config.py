from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ZOVAPEX_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    # Runtime role. Must not own the tables and must not bypass row level security.
    database_url: str = "postgresql+psycopg://zovapex_app:zovapex_app@localhost:5432/zovapex"
    # Table owner. Used by Alembic only; never given to the API or worker processes.
    migration_database_url: str = ""
    database_pool_size: int = 10

    redis_url: str = "redis://localhost:6379/0"

    web_origin: str = "http://localhost:3000"
    cookie_secure: bool = False
    session_idle_days: int = 14
    session_absolute_days: int = 60

    rate_limit_enabled: bool = True
    # Reverse proxies in front of the API that append to X-Forwarded-For. 0 ignores the header.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)

    mail_backend: Literal["smtp", "console"] = "console"
    mail_from: str = "Zovapex <no-reply@localhost>"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False

    # Encrypts customers' provider credentials. Comma-separated "name:base64 of 32 bytes". The first
    # key encrypts; the others can still decrypt, which is what makes rotation possible.
    credential_keys: str = ""

    # Address of the website visitor service. Empty switches website research off.
    visitor_url: str = ""

    # Screenshots go to the bucket when one is named, otherwise to the folder. The API and the
    # workers must see the same folder.
    storage_folder: str = "storage"
    storage_bucket: str = ""
    storage_endpoint_url: str = ""
    storage_region: str = ""

    sentry_dsn: str = ""
    otel_exporter_otlp_endpoint: str = ""
    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def session_cookie_name(self) -> str:
        # The __Host- prefix makes browsers refuse the cookie without Secure and Path=/.
        return "__Host-zovapex_session" if self.cookie_secure else "zovapex_session"

    @model_validator(mode="after")
    def reject_unsafe_production(self) -> Self:
        if not self.is_production:
            return self
        problems = []
        if not self.cookie_secure:
            problems.append("ZOVAPEX_COOKIE_SECURE must be true")
        if not self.web_origin.startswith("https://"):
            problems.append("ZOVAPEX_WEB_ORIGIN must use https")
        if "zovapex_app:zovapex_app@" in self.database_url:
            problems.append("ZOVAPEX_DATABASE_URL uses the development password")
        if self.mail_backend != "smtp":
            problems.append("ZOVAPEX_MAIL_BACKEND must be smtp (console logs account links)")
        if not self.rate_limit_enabled:
            problems.append("ZOVAPEX_RATE_LIMIT_ENABLED must be true")
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
