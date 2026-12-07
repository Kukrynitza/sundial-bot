from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    bot_token: str = ""
    allowed_user_ids: str = ""
    owner_id: int | None = None
    pass_rw_proxy: str = ""
    pass_rw_use_google_proxy: bool = True

    @property
    def allowed_ids(self) -> set[int]:
        raw = self.allowed_user_ids.strip()
        if not raw:
            return set()
        result: set[int] = set()
        for part in raw.replace(";", ",").split(","):
            part = part.strip()
            if part:
                try:
                    result.add(int(part))
                except ValueError:
                    continue
        return result


settings = Settings()
