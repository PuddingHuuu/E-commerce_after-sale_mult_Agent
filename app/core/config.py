from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables and .env."""

    app_name: str = "orange-after-sale"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    database_url: str = "sqlite:///./orange_after_sale.db"
    db_echo: bool = False

    # ChromaDB 向量库（Tailscale 内网 HTTP 服务）
    chroma_enabled: bool = False
    chroma_host: str = "127.0.0.1"
    chroma_port: int = 8000
    chroma_ssl: bool = False
    chroma_token: str = ""
    chroma_collection: str = "after_sale_knowledge"

    # 千问 Embedding（OpenAI 兼容 /embeddings 接口）
    embedding_enabled: bool = False
    embedding_api_key: str = ""
    embedding_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_model: str = "qwen3.7-text-embedding"
    embedding_dim: int = 1024
    embedding_batch_size: int = 10
    embedding_timeout_seconds: float = 30.0
    embedding_max_retries: int = 2

    # 语义召回
    semantic_min_score: float = 0.35
    semantic_top_k: int = 3

    session_ttl_days: int = 3
    platform_register_invite_code: str = "CHANGE_ME_PLATFORM_INVITE_CODE"

    llm_provider: str = "deepseek"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-flash"
    llm_json_mode: bool = True
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    llm_temperature: float = 0.2
    llm_max_tokens: int = 1200
    ai_confidence_threshold: float = 0.5

    # 非未发货阶段：用户确认满意后，退款金额超过该值转人工审核
    order_update_auto_max_refund: float = 100.0

    # 已付款未发货订单：买家确认后直接退款/取消，不再受金额上限限制
    auto_approve_unshipped_refund: bool = True

    # 替代方案出现后，买家未选择的自动关闭时限（分钟）
    action_proposal_timeout_minutes: int = 60

    # LangSmith 观测；没有 Key 或关闭时不产生外部请求
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "orange-after-sale"
    langsmith_endpoint: str = "https://api.smith.langchain.com"

    model_config = SettingsConfigDict(
        # Anchor .env to the repository root. PyCharm may launch a script with
        # a different working directory, and a relative .env path would silently
        # fall back to default settings.
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
