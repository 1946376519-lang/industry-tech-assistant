from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    api_key: str | None = field(default=None, repr=False)
    model: str = "deepseek-flash"
    base_url: str = "https://api.deepseek.com"
    reranker_base_url: str = "http://127.0.0.1:8765"
    openalex_api_key: str | None = field(default=None, repr=False)
    # Direct construction stays opt-in for existing offline MockTransport callers.
    runtime_protection_enabled: bool = False
    runtime_budget_cny: str = "2"
    runtime_ledger_path: Path = Path("outputs/model-runtime/ledger.sqlite3")
    runtime_max_calls_per_day: int = 100
    runtime_queue_limit: int = 8
    runtime_queue_timeout_s: float = 30

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip() not in ("", "your_api_key_here"))


def load_settings() -> Settings:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    return Settings(
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        model=os.getenv("DEEPSEEK_MODEL") or "deepseek-flash",
        base_url=os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com",
        reranker_base_url=os.getenv("RERANKER_BASE_URL") or "http://127.0.0.1:8765",
        openalex_api_key=os.getenv("OPENALEX_API_KEY"),
        runtime_protection_enabled=(os.getenv("MODEL_RUNTIME_PROTECTION_ENABLED") or "true").lower() not in {"0", "false", "no"},
        runtime_budget_cny=os.getenv("MODEL_RUNTIME_DAILY_BUDGET_CNY") or "2",
        runtime_ledger_path=Path(os.getenv("MODEL_RUNTIME_LEDGER_PATH") or "outputs/model-runtime/ledger.sqlite3"),
        runtime_max_calls_per_day=int(os.getenv("MODEL_RUNTIME_MAX_CALLS_PER_DAY") or "100"),
        runtime_queue_limit=int(os.getenv("MODEL_RUNTIME_QUEUE_LIMIT") or "8"),
        runtime_queue_timeout_s=float(os.getenv("MODEL_RUNTIME_QUEUE_TIMEOUT_S") or "30"),
    )
