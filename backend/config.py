"""Runtime settings via pydantic-settings.

All file paths resolve to absolute paths at construction time, so the rest of
the app never depends on the current working directory.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ISHTAR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    dev: bool = False
    data_dir: Path = Path("/app/data")
    download_dir: Path = Path("/app/downloads")
    clip_ttl_hours: int = 24
    max_bytes: int = 25 * 1024 * 1024
    max_seconds: float = 60.0
    host: str = "0.0.0.0"
    port: int = 8000

    def model_post_init(self, __context) -> None:
        self.data_dir = self.data_dir.expanduser().resolve()
        self.download_dir = self.download_dir.expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "clips").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "pets").mkdir(parents=True, exist_ok=True)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings_for_tests(**overrides) -> Settings:
    """Tests use this to point the app at a temp data dir."""
    global _settings
    _settings = Settings(**overrides)
    return _settings
