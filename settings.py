from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)


class SettingsError(Exception):
    """Raised when mandatory settings are missing."""


# The configuration file lives in the project root (next to main.py),
# regardless of the directory the program is launched from.
CONFIG_FILE = Path(__file__).resolve().parent / "config.toml"


class OidcSettings(BaseModel):
    realm: str = ""
    username: str = ""
    password: str = ""
    client_id: str = ""
    scope: str = "openid"


class Settings(BaseSettings):
    """Settings loaded from environment variables and from config.toml."""

    model_config = SettingsConfigDict(
        toml_file=CONFIG_FILE,
        env_nested_delimiter="__",
        nested_model_default_partial_update=True,
    )

    base_url: str = ""
    oidc: OidcSettings = Field(default_factory=OidcSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            env_settings,
            TomlConfigSettingsSource(settings_cls),
        )

    def missing(self) -> list[str]:
        """Names of the mandatory settings that were not provided."""
        required = {
            "base_url": self.base_url,
            "oidc.realm": self.oidc.realm,
            "oidc.username": self.oidc.username,
            "oidc.password": self.oidc.password,
            "oidc.client_id": self.oidc.client_id,
        }
        return [name for name, value in required.items() if not value]

    def check(self) -> None:
        """Raise SettingsError if a mandatory setting was not provided."""
        missing = self.missing()
        if missing:
            raise SettingsError(
                "Missing configuration: "
                + ", ".join(missing)
                + ". Set them in config.toml (next to main.py) or via environment variables."
            )


settings = Settings()
