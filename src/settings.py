from dataclasses import dataclass
from pathlib import Path
import os
import tomllib

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def project_env(name: str, default: str = "") -> str:
    """Read the current project setting, with support for pre-rename environments."""
    return os.getenv(f"CODE_MIND_AI_{name}", os.getenv(f"CODELENS_{name}", default))


@dataclass(frozen=True)
class Settings:
    chunk_size: int = 24
    overlap: int = 5
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_revision: str | None = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
    embedding_device: str = "cpu"
    batch_size: int = 32
    cache_dir: Path = ROOT / ".cache" / "embeddings"
    dense_enabled: bool = True
    rrf_constant: int = 60
    fusion_depth: int = 30
    provider: str = "extractive"
    llm_url: str = ""
    llm_model: str = ""
    api_key: str = ""
    local_root: Path | None = None
    temperature: float = 0
    seed: int = 42
    max_tokens: int = 280
    context_chars: int = 18000
    context_window: int = 8192


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    path = Path(project_env("CONFIG", str(ROOT / "configs/default.toml")))
    with path.open("rb") as stream:
        config = tomllib.load(stream)
    embedding = config["embedding"]
    default_model = embedding["model"]
    model = project_env("EMBEDDING_MODEL", default_model)
    local = project_env("LOCAL_ROOT")
    return Settings(
        **config["index"], **config["retrieval"], **config["generation"],
        embedding_model=model,
        embedding_revision=project_env("EMBEDDING_REVISION", embedding.get("revision", "") if model == default_model else "") or None,
        embedding_device=project_env("DEVICE", embedding["device"]),
        batch_size=embedding["batch_size"],
        cache_dir=Path(project_env("CACHE", str(ROOT / ".cache/embeddings"))),
        dense_enabled=project_env("DENSE", "1") != "0",
        provider=project_env("LLM_PROVIDER", "extractive"),
        llm_url=project_env("LLM_URL"),
        llm_model=project_env("LLM_MODEL"),
        api_key=project_env("LLM_API_KEY"),
        local_root=Path(local).expanduser().resolve() if local else None,
    )
