"""Run identity, revision capture and paced, admission-gated LLM clients per provider."""

import json
import os
from pathlib import Path
import subprocess
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import dotenv_values

from pmem.config import Configuration, LLMSettings, Provider, ProviderModel
from pmem.concurrency import AdaptiveRequestGate, RequestPacer
from pmem.llm.client import LLMClient
from pmem.recording import write_json


ROOT = Path(__file__).resolve().parents[2]


def ensure_config_identity(path: Path, payload: dict) -> None:
    """Record a non-secret run configuration once, or require an exact resume match."""
    if path.exists():
        try:
            recorded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Invalid recorded configuration at {path}; use a fresh directory") from exc
        if recorded != payload:
            raise ValueError(f"Configuration differs from {path}; use a fresh directory")
        return
    if path.parent.exists() and any(path.parent.iterdir()):
        raise ValueError(f"Existing run has no recorded configuration at {path}; use a fresh directory")
    write_json(path, payload)


def revision() -> dict:
    def git(*args):
        result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None
    return {"branch": git("branch", "--show-current"), "commit": git("rev-parse", "HEAD"),
            "working_tree": git("status", "--short")}


def parallel(tasks: dict, workers: int, label: str) -> None:
    """Run named zero-argument tasks; report every failure, then exit if any failed."""
    failures = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(task): name for name, task in tasks.items()}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception:
                failures.append(futures[future])
                print(f"[{label}] FAILED {futures[future]}\n{traceback.format_exc()}", flush=True)
    print(f"[{label}] finished {len(tasks) - len(failures)}/{len(tasks)}", flush=True)
    if failures:
        raise SystemExit(f"{label}: {len(failures)} failed: {failures[:10]}")


class Clients:
    """One client per key ``<group>/<name>``: responses are cached under
    ``<cache>/<group>/cache`` (``cache`` defaults to ``<output>/plugins``), errors under
    ``<output>/plugins/<group>/errors/<name>``. ``offline`` replays and never sends."""

    def __init__(self, config: Configuration, output: Path, *, cache: Path | None = None, offline: bool = False):
        self.config, self.output = config, output
        self.cache, self.offline = cache or output / "plugins", offline
        if not isinstance(config.providers, dict):
            raise ValueError("Provider file paths must be resolved by load_file")
        self.providers = config.providers
        self.env = {k: v for k, v in dotenv_values(config.env_file).items() if v is not None}
        credential_names = {provider.api_key_env for provider in self.providers.values()}
        self.env.update({name: os.environ[name] for name in credential_names if name in os.environ})
        self._gates: dict[str, AdaptiveRequestGate] = {}
        self._pacers: dict[str, RequestPacer] = {}

    def __call__(self, model: str | None, key: str, *, llm: LLMSettings | None = None):
        provider, configured = self._resolve(model)
        provider_name = model.split("/", 1)[0]
        workers = getattr(self.config.execution, "workers", 1)
        gate = self._gates.setdefault(provider_name, AdaptiveRequestGate(ceiling=workers, initial=workers))
        pacer = self._pacers.setdefault(
            provider_name, RequestPacer(self.config.execution.requests_per_second)
        )
        key_path = Path(key)
        settings = LLMSettings.model_validate({
            **(llm if llm is not None else self.config.llm).model_dump(),
            **configured.settings,
        })
        return LLMClient(base_url=provider.base_url,
                         api_key=self.env[provider.api_key_env], model=configured.id,
                         settings=settings, cache_dir=self.cache / key_path.parent / "cache",
                         error_dir=self.output / "plugins" / key_path.parent / "errors" / key_path.name,
                         max_infra_retries=self.config.execution.retries,
                         before_request=pacer.wait, request_gate=gate, offline=self.offline)

    def _resolve(self, selector: str | None) -> tuple[Provider, ProviderModel]:
        if selector is None:
            raise ValueError("A configured provider/model selector is required")
        if selector.count("/") != 1:
            raise ValueError(f"Invalid model selector {selector!r}; expected provider/model")
        provider_name, model_name = selector.split("/", 1)
        provider = self.providers.get(provider_name)
        if provider is None:
            raise ValueError(f"Unknown provider in model selector {selector!r}")
        model = provider.models.get(model_name)
        if model is None:
            raise ValueError(f"Unknown model in selector {selector!r}")
        if not self.env.get(provider.api_key_env):
            raise ValueError(f"Missing credential environment variable {provider.api_key_env!r} for {selector!r}")
        return provider, model
