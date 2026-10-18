"""Explicit provider/model and LLM transport configuration, and the YAML config loader."""

from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator
import yaml


class LLMSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, protected_namespaces=())

    temperature: float = 0.0
    max_tokens: int = 2048
    token_limit_field: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    timeout_s: int = 120
    thinking: dict | None = None
    enable_thinking: bool | None = None
    # Where requests with a json_schema response_format go: providers whose chat completions
    # reject json_schema but whose Responses API accepts it (DeepSeek) set "responses".
    # A transport detail, not part of the logical request: excluded from dumps, so run identities
    # and cache keys do not change.
    schema_endpoint: Literal["chat", "responses"] = Field(default="chat", exclude=True)


class ProviderModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, protected_namespaces=())

    id: str
    settings: dict = Field(default_factory=dict)

    @field_validator("settings")
    @classmethod
    def validate_settings(cls, value: dict) -> dict:
        # Validate names and values while retaining only explicit overrides.
        LLMSettings.model_validate(value)
        return value


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str
    api_key_env: str
    models: dict[str, ProviderModel]


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Execution(ConfigModel):
    retries: int = Field(default=2, ge=1)
    requests_per_second: float | None = None


class Configuration(ConfigModel):
    execution: Execution = Field(default_factory=Execution)
    providers: dict[str, Provider] | Path = Field(default_factory=dict)
    env_file: Path = Path("../.env")
    llm: LLMSettings = Field(default_factory=LLMSettings)


C = TypeVar("C", bound=Configuration)


def load_file(path: Path, schema: type[C]) -> C:
    """Load a YAML config; a ``providers`` path and ``env_file`` are relative to the file."""
    path = path.resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(raw.get("providers"), str):
        raw["providers"] = yaml.safe_load((path.parent / raw["providers"]).resolve().read_text(encoding="utf-8"))
    config = schema.model_validate(raw)
    config.env_file = (path.parent / config.env_file).resolve()
    return config
