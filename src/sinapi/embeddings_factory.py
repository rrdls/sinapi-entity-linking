from __future__ import annotations

"""
Fábrica de embeddings densos.
Delega para config.models.get_embeddings() (fonte única de verdade).
"""

import sys
from typing import Optional, Tuple

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
from config.models import get_embeddings  # noqa: E402


def build_dense_embeddings(
    *,
    provider: str,
    model: str,
    vector_size: int,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    ollama_num_ctx: Optional[int] = None,
) -> Tuple[object, int]:
    """
    Constrói um objeto de embeddings denso e retorna (embedding, vector_size).
    Wrapper fino sobre config.models.get_embeddings().
    """
    return get_embeddings(
        provider=provider,
        model=model,
        vector_size=vector_size,
        base_url=base_url,
        api_key=api_key,
        ollama_num_ctx=ollama_num_ctx,
    )
