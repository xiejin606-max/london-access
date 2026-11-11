from .localization import t
from pathlib import Path
import os
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT / "api" / ".env"),
        env_file_encoding="utf-8", extra="ignore",
        hide_input_in_errors=True,
    )
    ors_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    deepseek_api_key: SecretStr = SecretStr("")
    tfl_app_key: SecretStr = SecretStr("")
    llm_provider: Literal["auto", "gemini", "openai", "deepseek", "local"] = "auto"
    llm_model: str = Field(default="", max_length=100, pattern=r"^[a-zA-Z0-9._-]*$")
    deepseek_model: str = Field(default="deepseek-flash", max_length=100, pattern=r"^[a-zA-Z0-9._-]+$")
    gemini_model: str = Field(default="", max_length=100, pattern=r"^[a-zA-Z0-9._-]*$")
    openai_model: str = Field(default="", max_length=100, pattern=r"^[a-zA-Z0-9._-]*$")
    app_environment: Literal['local', 'beta'] = 'local'
    public_base_url: str = ''
    beta_username: str = 'tester'
    beta_password: SecretStr = SecretStr('')
    storage_backend: Literal['sqlite', 'firestore'] = 'sqlite'
    data_path: Path = ROOT / '.runtime' / 'navigation.db'
    google_cloud_project: str = ''
    firestore_database: str = '(default)'
    firestore_compress_payloads: bool = False
    street_manager_enabled: bool = False
    street_manager_allowed_topics: str = ''
    beta_chat_per_minute: int = Field(default=4, ge=1, le=60)
    beta_chat_per_day: int = Field(default=150, ge=1, le=10000)
    beta_navigation_per_minute: int = Field(default=30, ge=1, le=300)
    beta_navigation_per_day: int = Field(default=500, ge=1, le=100000)

    @model_validator(mode='after')
    def deployment_settings(self):
        from urllib.parse import urlsplit
        from .sns import OFFICIAL_TOPICS
        if self.street_manager_allowed_topics:
            topics = {x.strip() for x in self.street_manager_allowed_topics.split(',') if x.strip()}
            if not topics or not topics <= OFFICIAL_TOPICS:
                raise ValueError('Only official Street Manager production topics are supported')
        if self.storage_backend == 'firestore' and not self.google_cloud_project:
            raise ValueError('GOOGLE_CLOUD_PROJECT is required for Firestore')
        if (os.environ.get('K_SERVICE') or os.environ.get('RENDER') == 'true') and (
                self.app_environment != 'beta' or self.storage_backend != 'firestore'):
            raise ValueError('Cloud hosting requires APP_ENVIRONMENT=beta and STORAGE_BACKEND=firestore')
        if self.app_environment == 'beta':
            self.public_base_url = self.public_base_url or os.environ.get('RENDER_EXTERNAL_URL', '')
            if len(self.beta_password.get_secret_value()) < 20 or not self.beta_username or ':' in self.beta_username:
                raise ValueError('Beta deployment requires a username and a password of at least 20 characters')
            if self.public_base_url:
                url = urlsplit(self.public_base_url)
                if (url.scheme != 'https' or not url.netloc or url.username or url.password
                        or url.path not in ('', '/') or url.query or url.fragment):
                    raise ValueError('PUBLIC_BASE_URL must be a plain HTTPS origin')
        return self

    @property
    def street_manager_topics(self):
        from .sns import OFFICIAL_TOPICS
        return {x.strip() for x in self.street_manager_allowed_topics.split(',') if x.strip()} or OFFICIAL_TOPICS

    @property
    def chat_provider(self) -> str:
        if self.llm_provider != "auto":
            return self.llm_provider
        if self.deepseek_api_key.get_secret_value().strip():
            return "deepseek"
        return "gemini" if self.gemini_api_key.get_secret_value().strip() else "openai"

    def provider_model(self, provider: str) -> str:
        explicit = getattr(self, provider + "_model", "")
        legacy_provider = self.llm_provider if self.llm_provider != "auto" else (
            "gemini" if self.gemini_api_key.get_secret_value().strip() else "openai")
        return explicit or (self.llm_model if provider == legacy_provider else "")

    @property
    def chat_model(self) -> str:
        return self.provider_model(self.chat_provider)

    def provider_configured(self, provider: str) -> bool:
        key = getattr(self, provider + "_api_key", SecretStr(""))
        return bool(key.get_secret_value().strip() and self.provider_model(provider))

    @property
    def chat_models(self) -> list[dict]:
        names = {"deepseek": "DeepSeek Flash", "gemini": "Gemini", "openai": "OpenAI"}
        return [{"id": p, "label": names[p], "model": self.provider_model(p)}
                for p in names if self.provider_configured(p)] + [
                    {"id": "local", "label": t("基础助手（不调用模型）"), "model": None}]

    @property
    def default_chat_model(self) -> str:
        return self.chat_provider if self.chat_model_configured else "local"

    def for_chat_model(self, provider: str):
        # Resolve legacy configuration before making a request-scoped copy.
        return self.model_copy(update={"llm_provider": provider,
            "gemini_model": self.provider_model("gemini"),
            "openai_model": self.provider_model("openai"), "llm_model": ""})

    @property
    def chat_model_configured(self) -> bool:
        return self.provider_configured(self.chat_provider)

    @property
    def tfl_configured(self) -> bool:
        return bool(self.tfl_app_key.get_secret_value().strip())

    @property
    def ors_configured(self) -> bool:
        return bool(self.ors_api_key.get_secret_value().strip())
