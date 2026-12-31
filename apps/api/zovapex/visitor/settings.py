from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class VisitorSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ZOVAPEX_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    # Shown to site owners in the user agent, so they can find out who visits and object.
    visitor_contact_url: str = ""
    visitor_concurrency: int = 2
    # Chromium's own sandbox. It cannot start as root or without the seccomp profile in infra/.
    visitor_sandbox: bool = True
    # Automated tests only: "name=address:port", comma-separated.
    visitor_test_hosts: str = ""

    @property
    def test_hosts(self) -> dict[str, tuple[str, int]]:
        hosts = {}
        for entry in filter(None, self.visitor_test_hosts.split(",")):
            name, _, target = entry.partition("=")
            address, _, port = target.rpartition(":")
            hosts[name] = (address, int(port))
        return hosts

    @model_validator(mode="after")
    def reject_unsafe(self) -> Self:
        if self.visitor_test_hosts and self.environment != "test":
            raise ValueError("ZOVAPEX_VISITOR_TEST_HOSTS is only for automated tests")
        if self.environment == "production":
            if not self.visitor_sandbox:
                raise ValueError("ZOVAPEX_VISITOR_SANDBOX must be true in production")
            if not self.visitor_contact_url.startswith("https://"):
                raise ValueError("ZOVAPEX_VISITOR_CONTACT_URL must be a page about your robot")
        return self


@lru_cache
def get_settings() -> VisitorSettings:
    return VisitorSettings()
