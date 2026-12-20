"""
Unified model configuration for LLMs and Embeddings.

Supports three providers:
  - OpenAI (direct API)
  - OpenRouter (via OpenAI-compatible endpoint)
  - Ollama (local)

Usage:
    from config.models import get_llm, get_embeddings, MODELS, list_models
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, List, NotRequired, Optional, Tuple, TypedDict

from dotenv import load_dotenv

# Load .env from project root (two levels up from src/config/)
_project_root = Path(__file__).resolve().parent.parent.parent
load_dotenv(_project_root / ".env")

from langchain_openai import ChatOpenAI

try:
    from langchain_openai import OpenAIEmbeddings
except Exception:  # pragma: no cover
    OpenAIEmbeddings = None  # type: ignore[assignment]

try:
    from langchain_ollama import ChatOllama
except Exception:  # pragma: no cover
    ChatOllama = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# LLM Model Registry
# ---------------------------------------------------------------------------

MODELS: dict[str, dict[str, Any]] = {
    # OpenAI Direct API
    "gpt-4o-openai": {"provider": "openai", "model": "gpt-4o"},
    "gpt-5.5-openai": {"provider": "openai", "model": "gpt-5.5", "reasoning": {"effort": "low"}},
    "gpt-5.4-mini-openai": {"provider": "openai", "model": "gpt-5.4-mini", "reasoning": {"effort": "high"}},
    "gpt-5.4-nano-openai": {
        "provider": "openai", "model": "gpt-5.4-nano", "reasoning": {"effort": "medium"},
        "max_output_tokens": 8192,
    },
    "gpt-6-luna-openai": {"provider": "openai", "model": "gpt-6-luna", "reasoning": {"effort": "low"}},
    "gpt-5-mini-openai": {"provider": "openai", "model": "gpt-5-mini"},
    "gpt-4-turbo": {"provider": "openai", "model": "gpt-4-turbo"},
    "gpt-4.1-mini": {"provider": "openai", "model": "gpt-4.1-mini"},
    "o1-preview": {"provider": "openai", "model": "o1-preview"},
    "o1-mini": {"provider": "openai", "model": "o1-mini"},
    
    "gpt-oss-120b": {"provider": "openrouter", "model": "openai/gpt-oss-120b"},
    "gpt-oss-20b": {"provider": "openrouter", "model": "openai/gpt-oss-20b"},

    # OpenRouter Models
    "gemini-2.5-pro-high": {"provider": "openrouter", "model": "google/gemini-2.5-pro-preview-05-06"},
    "gemini-2.5-pro-low": {"provider": "openrouter", "model": "google/gemini-2.5-pro-preview-05-06"},
    "gemini-2.5-flash": {"provider": "openrouter", "model": "google/gemini-2.5-flash-preview-05-20"},
    "claude-3.5-sonnet": {"provider": "openrouter", "model": "anthropic/claude-sonnet-4-20250514"},
    "claude-3.5-sonnet-thinking": {"provider": "openrouter", "model": "anthropic/claude-sonnet-4-20250514"},
    "claude-3.5-opus-thinking": {"provider": "openrouter", "model": "anthropic/claude-opus-4-20250514"},
    "gpt-4o": {"provider": "openrouter", "model": "openai/gpt-4o"},
    "claude-haiku-4.5": {"provider": "openrouter", "model": "anthropic/claude-haiku-4.5"},
    "claude-sonnet-4.5": {"provider": "openrouter", "model": "anthropic/claude-sonnet-4.5"},
    "qwen3-coder-30b-a3b-instruct": {"provider": "openrouter", "model": "qwen/qwen3-coder-30b-a3b-instruct"},

    "gpt-5.4-mini": {"provider": "openrouter", "model": "openai/gpt-5.4-mini"},
    "gpt-5.4-nano": {"provider": "openrouter", "model": "openai/gpt-5.4-nano"},
    "gemini-3.1-flash-lite": {
        "provider": "openrouter", "model": "google/gemini-3.1-flash-lite", "reasoning": {"effort": "medium"},
        "max_output_tokens": 8192, "service_tier": "flex",
    },
    "inkling-2-mini": {
        "provider": "openrouter", "model": "thinkingmachines/inkling-2-mini", "reasoning": {"effort": "medium"},
        "max_output_tokens": 8192,
    },
    "qwen3.8-flash": {
        "provider": "openrouter", "model": "qwen/qwen3.8-flash", "reasoning": {"enabled": True, "max_tokens": 4096},
        "max_output_tokens": 8192,
    },
    "mistral-small-2603": {"provider": "openrouter", "model": "mistralai/mistral-small-2603"},
    "ministral-14b-2512": {"provider": "openrouter", "model": "mistralai/ministral-14b-2512"},
    "qwen3-coder-flash": {"provider": "openrouter", "model": "qwen/qwen3-coder-flash"},
    "qwen3-coder-next": {"provider": "openrouter", "model": "qwen/qwen3-coder-next"},
    "qwen3-32b": {"provider": "openrouter", "model": "qwen/qwen3-32b"},
    "qwen3-14b": {"provider": "openrouter", "model": "qwen/qwen3-14b"},
    "qwen3-8b": {"provider": "openrouter", "model": "qwen/qwen3-8b"},
    "qwen3.5-plus": {"provider": "openrouter", "model": "qwen/qwen3.5-plus-02-15"},
    "qwen3.5-9b": {"provider": "openrouter", "model": "qwen/qwen3.5-9b"},
    "qwen3.6-27b": {"provider": "openrouter", "model": "qwen/qwen3.6-27b"},
    "qwen3.6-35b-a3b": {"provider": "openrouter", "model": "qwen/qwen3.6-35b-a3b"},
    "qwen3.7-plus": {"provider": "openrouter", "model": "qwen/qwen3.7-plus"},
    "gemma-4-31b-it": {"provider": "openrouter", "model": "google/gemma-4-31b-it"},
    "gemma-3-27b-it": {"provider": "openrouter", "model": "google/gemma-3-27b-it"},
    "gemma-3-12b-it": {"provider": "openrouter", "model": "google/gemma-3-12b-it"},
    "nemotron-3-nano-30b-a3b": {"provider": "openrouter", "model": "nvidia/nemotron-3-nano-30b-a3b"},
    "granite-4.1-8b": {"provider": "openrouter", "model": "ibm-granite/granite-4.1-8b"},
    "llama-4-maverick": {"provider": "openrouter", "model": "meta-llama/llama-4-maverick"},
    "llama-4-scout": {"provider": "openrouter", "model": "meta-llama/llama-4-scout"},
   
    

    "gpt-5-nano": {"provider": "openrouter", "model": "openai/gpt-5-nano"},
    "gpt-5-mini": {"provider": "openrouter", "model": "openai/gpt-5-mini"},
    "glm-4.7-flash": {"provider": "openrouter", "model": "z-ai/glm-4.7-flash"},
    "glm-4.7": {"provider": "openrouter", "model": "z-ai/glm-4.7", "reasoning": {"effort": "low"}},
    "glm-4-32b": {"provider": "openrouter", "model": "z-ai/glm-4-32b"},
    "glm-5": {"provider": "openrouter", "model": "z-ai/glm-5", "reasoning": {"effort": "low"}},
    # Ollama Local
    "deepseek-r1:8b": {"provider": "ollama", "model": "deepseek-r1:8b"},
    "qwen3:4b-instruct": {"provider": "ollama", "model": "qwen3:4b-instruct"},
    "qwen3.5:9b-ollama": {"provider": "ollama", "model": "qwen3.5:9b"},
    "qwen2.5:3b": {"provider": "ollama", "model": "qwen2.5:3b"},
    "llama3.2:3b": {"provider": "ollama", "model": "llama3.2:3b"},
    "gemma3:4b": {"provider": "ollama", "model": "gemma3:4b"},
    # Ollama Cloud (requires OLLAMA_API_KEY)
    "gpt-oss-120b-ollama": {"provider": "ollama", "model": "gpt-oss:120b-cloud"},
    "gpt-oss-20b-ollama": {"provider": "ollama", "model": "gpt-oss:20b-cloud"},
    "qwen3-coder-480b-ollama": {"provider": "ollama", "model": "qwen3-coder:480b-cloud"},
    "qwen3-vl-235b-ollama": {"provider": "ollama", "model": "qwen3-vl:235b-cloud"},
    "qwen3-coder-next-ollama": {"provider": "ollama", "model": "qwen3-coder-next:cloud"},
    "ministral-3-14b-ollama": {"provider": "ollama", "model": "ministral-3:14b-cloud"},
    "qwen3-next-80b-ollama": {"provider": "ollama", "model": "qwen3-next:80b-cloud"},
}


def list_models() -> List[str]:
    """Return all available model keys."""
    return list(MODELS.keys())


# ---------------------------------------------------------------------------
# LLM Factory
# ---------------------------------------------------------------------------


class LLMConfig(TypedDict):
    provider: str
    model: str
    reasoning: dict[str, Any] | str | bool | None
    max_output_tokens: NotRequired[int]
    service_tier: NotRequired[str]


def resolve_llm_config(
    model_key: str,
    reasoning_effort: str | None = None,
) -> LLMConfig | None:
    """Resolve the provider's reasoning setting without loading credentials or clients."""
    config = MODELS.get(model_key)
    if config is None:
        return None

    provider = config["provider"]
    default_reasoning = config.get("reasoning")
    option = reasoning_effort.lower() if isinstance(reasoning_effort, str) else None
    disabled = option in {"none", "off", "false", "0", "no"}
    enabled = option in {"on", "true", "1", "yes"}

    reasoning = None
    if provider == "openai":
        if disabled:
            reasoning = {"effort": "none"} if default_reasoning else None
        elif reasoning_effort:
            reasoning = {"effort": reasoning_effort}
        elif default_reasoning:
            reasoning = {"effort": default_reasoning["effort"]}
    elif provider == "openrouter":
        if disabled or enabled:
            reasoning = {"enabled": enabled}
        elif reasoning_effort:
            reasoning = {"effort": reasoning_effort}
        elif default_reasoning:
            reasoning = dict(default_reasoning)
    elif provider == "ollama":
        if disabled:
            reasoning = False
        elif reasoning_effort:
            reasoning = reasoning_effort
        elif isinstance(default_reasoning, dict):
            reasoning = default_reasoning.get("effort")
        else:
            reasoning = default_reasoning

    resolved: LLMConfig = {"provider": provider, "model": config["model"], "reasoning": reasoning}
    if "max_output_tokens" in config:
        resolved["max_output_tokens"] = config["max_output_tokens"]
    if "service_tier" in config:
        resolved["service_tier"] = config["service_tier"]
    return resolved


def get_llm(
    model_key: str = "claude-haiku-4.5",
    *,
    temperature: float = 0,
    reasoning_effort: str | None = None,
) -> Any:
    """
    Returns a configured LLM instance (OpenAI, OpenRouter, or Ollama).

    Args:
        model_key: Key from MODELS dict (e.g., 'gpt-4o-openai', 'claude-haiku-4.5', 'deepseek-r1:8b')
        temperature: Sampling temperature (default: 0 for deterministic)
        reasoning_effort: Optional override for reasoning effort (e.g., 'low', 'medium', 'high')

    Returns:
        ChatOpenAI or ChatOllama instance

    Raises:
        ValueError: If model_key is unknown or required credentials missing
    """
    config = resolve_llm_config(model_key, reasoning_effort)
    if config is None:
        available = ", ".join(MODELS.keys())
        raise ValueError(f"Unknown model '{model_key}'. Available: {available}")

    provider = config["provider"]
    model_name = config["model"]
    reasoning_config = config["reasoning"]

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found in environment")

        kwargs_oa = {
            "model": model_name,
            "openai_api_key": api_key,
            "temperature": temperature,
        }
        if "max_output_tokens" in config:
            kwargs_oa["max_tokens"] = config["max_output_tokens"]
        if isinstance(reasoning_config, dict):
            kwargs_oa["reasoning_effort"] = reasoning_config["effort"]
            print(f"🤖 Using OpenAI Direct: {model_key} ({model_name}) [reasoning: {reasoning_config}]")
        else:
            print(f"🤖 Using OpenAI Direct: {model_key} ({model_name})")

        return ChatOpenAI(**kwargs_oa)

    elif provider == "openrouter":
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY not found in environment")

        extra_body = {}
        if "max_output_tokens" in config:
            extra_body["max_tokens"] = config["max_output_tokens"]
            extra_body["provider"] = {"require_parameters": True}
        if "service_tier" in config:
            extra_body["service_tier"] = config["service_tier"]
        if isinstance(reasoning_config, dict):
            extra_body["reasoning"] = reasoning_config
            print(f"☁️  Using OpenRouter: {model_key} ({model_name}) [reasoning: {reasoning_config}]")
        else:
            print(f"☁️  Using OpenRouter: {model_key} ({model_name})")

        kwargs_or = {
            "model": model_name,
            "openai_api_key": api_key,
            "openai_api_base": "https://openrouter.ai/api/v1",
            "temperature": temperature,
        }
        if extra_body:
            kwargs_or["extra_body"] = extra_body
        return ChatOpenAI(**kwargs_or)

    elif provider == "ollama":
        if ChatOllama is None:
            raise ImportError("langchain-ollama not installed. Install with: pip install langchain-ollama")

        ollama_api_key = os.getenv("OLLAMA_API_KEY")
        use_cloud = str(model_name).endswith(":cloud")

        if use_cloud:
            if not ollama_api_key:
                raise ValueError(
                    f"OLLAMA_API_KEY not found for Ollama Cloud model '{model_key}'"
                )
            # Cloud mode: use OLLAMA_CLOUD_URL (separate from local OLLAMA_BASE_URL)
            ollama_base_url = os.getenv("OLLAMA_CLOUD_URL", "https://ollama.com")
            print(f"☁️  Using Ollama Cloud: {model_key} ({model_name})")
            print(f"   Server: {ollama_base_url}")
            kwargs = {
                "model": model_name,
                "base_url": ollama_base_url,
                "temperature": temperature,
                "client_kwargs": {
                    "headers": {"Authorization": f"Bearer {ollama_api_key}"}
                },
            }
        else:
            # Local mode: no auth needed
            ollama_base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
            print(f"🦙 Using Ollama Local: {model_key} ({model_name})")
            print(f"   Server: {ollama_base_url}")
            kwargs = {
                "model": model_name,
                "base_url": ollama_base_url,
                "temperature": temperature,
            }

        if reasoning_config is not None:
            kwargs["reasoning"] = reasoning_config
            label = "disabled" if reasoning_config is False else reasoning_config
            print(f"   Reasoning/think: {label}")

        try:
            return ChatOllama(**kwargs)
        except Exception as e:
            raise ConnectionError(
                f"Failed to connect to Ollama at {ollama_base_url}. "
                f"Make sure Ollama is running or API key is valid."
            ) from e

    else:
        raise ValueError(f"Unknown provider: {provider}")


# ---------------------------------------------------------------------------
# Embeddings Factory
# ---------------------------------------------------------------------------


def get_embeddings(
    *,
    provider: str,
    model: str,
    vector_size: int,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    ollama_num_ctx: Optional[int] = None,
) -> Tuple[Any, int]:
    """
    Build a dense embedding object.

    Args:
        provider: "openai", "ollama" or "google"
        model: embedding model name
        vector_size: vector dimension
        base_url: base URL (required for ollama, optional for others)
        api_key: API key (falls back to env vars for security)

    Returns:
        (embedding_object, vector_size)
    """
    provider_name = provider.lower()

    if provider_name == "openai":
        if OpenAIEmbeddings is None:
            raise ImportError("langchain-openai not installed.")
        resolved_key = api_key or os.getenv("OPENAI_API_KEY")
        if not resolved_key:
            raise ValueError("Provide api_key or set OPENAI_API_KEY in environment.")
        embeddings = OpenAIEmbeddings(model=model, api_key=resolved_key)
        return embeddings, vector_size

    if provider_name == "ollama":
        resolved_url = base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        if ollama_num_ctx is not None:
            from .ollama_embeddings import WindowedOllamaEmbeddings

            return WindowedOllamaEmbeddings(
                base_url=resolved_url, model=model, dimensions=vector_size, num_ctx=ollama_num_ctx,
            ), vector_size
        try:
            from langchain_ollama import OllamaEmbeddings
        except ImportError:
            raise ImportError("langchain-ollama not installed.")
        embeddings = OllamaEmbeddings(model=model, base_url=resolved_url, dimensions=vector_size)
        return embeddings, vector_size

    if provider_name == "google":
        try:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings
        except ImportError:
            raise ImportError("langchain-google-genai not installed.")
        resolved_key = api_key or os.getenv("GOOGLE_API_KEY")
        if not resolved_key:
            raise ValueError("Provide api_key or set GOOGLE_API_KEY in environment.")
        embeddings = GoogleGenerativeAIEmbeddings(model=model, google_api_key=resolved_key)
        return embeddings, vector_size

    raise ValueError(f"Unknown embedding provider: '{provider}'. Use: openai, ollama, google")
