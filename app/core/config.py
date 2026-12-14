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

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    tasks_webapp_url: str = ""
    tasks_webapp_secret: str = ""

    group_chat_id: int | None = None

    hosting_url: str = (
        "https://bot-hosting.net/dash/deployments/"
        "efca2bef-0601-4d5f-9a52-0744459f41f7"
    )
    hosting_repeat_days: int = 4
    hosting_first_due: str = "2026-12-17"

    tmdb_api_key: str = ""
    tmdb_session_id: str = ""
    tmdb_account_id: str = ""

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
