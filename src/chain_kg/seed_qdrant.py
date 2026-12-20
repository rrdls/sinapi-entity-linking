"""Seed a Qdrant collection with Chain KG service descriptions."""

from __future__ import annotations

import argparse
import hashlib
from math import isfinite
import os
from typing import Literal
from uuid import uuid4

import httpx
import json
from pathlib import Path

from qdrant_client import models

from src.chain_kg.kg_store import DEFAULT_KG_PATH
from src.chain_kg.qdrant_documents import (
    build_chain_kg_service_documents,
    chain_kg_qdrant_ids,
)
from src.sinapi.bm25_settings import bm25_length_statistics
from src.sinapi.qdrant_simple import QdrantSinapi, ascii_fold


DEFAULT_COLLECTION = "chain_kg_services"


KEYWORD_PAYLOAD_FIELDS = [
    "metadata.document_type",
    "metadata.codigo",
    "metadata.codigo_sinapi",
    "metadata.classe",
    "metadata.classe_sinapi",
    "metadata.classe_sinapi_primary",
    "metadata.caderno",
    "metadata.componente",
    "metadata.normalized_component",
    "metadata.attribute_names",
    "metadata.attribute_values",
    "metadata.attribute_pairs",
    "metadata.fonte_sinapi",
    "metadata.macroclasse_sinapi",
    "metadata.grupo_sinapi",
    "metadata.grupo_funcional_id",
    "metadata.grupo_funcional_label",
    "metadata.numero_revisao_sinapi",
]

INTEGER_PAYLOAD_FIELDS = [
    "metadata.attributes_count",
    "metadata.composition_items_count",
    "metadata.pagina_pdf",
]


def populate_chain_kg_qdrant(
    *,
    kg_path: Path = DEFAULT_KG_PATH,
    collection_name: str = DEFAULT_COLLECTION,
    qdrant_url: str = "http://localhost:6333",
    dense_provider: str = "ollama",
    dense_model: str = "qwen3-embedding:0.6b",
    dense_vector_size: int = 1024,
    dense_base_url: str | None = None,
    dense_api_key: str | None = None,
    ollama_num_ctx: int | None = None,
    bm25_language: str | None = None,
    bm25_avg_len: float | Literal["auto"] | None = None,
    recreate_collection: bool = True,
    create_payload_indexes: bool = True,
    limit: int | None = None,
    dry_run: bool = False,
) -> None:
    if ollama_num_ctx is not None and (dense_provider != "ollama" or not recreate_collection):
        raise ValueError("A janela explícita do Ollama exige a criação de uma coleção completa.")
    if (bm25_language is not None or bm25_avg_len is not None) and not recreate_collection:
        raise ValueError("Alterar a configuração do BM25 exige a criação de uma coleção completa.")
    documents = build_chain_kg_service_documents(
        kg_path, limit=limit, include_attribute_evidence=True,
    )
    print(f"Documentos Chain KG prontos para indexação: {len(documents)}")
    if not documents:
        raise ValueError("Nenhum serviço do KG foi convertido em documento.")

    length_stats = None
    if bm25_avg_len == "auto":
        length_stats = bm25_length_statistics(
            (ascii_fold(doc.page_content) for doc in documents), bm25_language or "english",
        )
        bm25_avg_len = length_stats["mean_terms"]
        print("Estatísticas do BM25:", json.dumps(length_stats, ensure_ascii=False))

    _print_sample(documents)
    if dry_run:
        print("Dry-run concluído. Nada foi enviado ao Qdrant.")
        return

    qdrant = QdrantSinapi(
        collection_name=collection_name,
        qdrant_url=qdrant_url,
        dense_provider=dense_provider,
        dense_model=dense_model,
        dense_size=dense_vector_size,
        dense_base_url=dense_base_url,
        dense_api_key=dense_api_key,
        ollama_num_ctx=ollama_num_ctx,
        bm25_language=bm25_language,
        bm25_avg_len=bm25_avg_len,
    )
    ollama_context = None
    if dense_provider == "ollama" and recreate_collection:
        from config.ollama_embeddings import WindowedOllamaEmbeddings

        probe = WindowedOllamaEmbeddings(
            base_url=dense_base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            model=dense_model, dimensions=dense_vector_size, num_ctx=ollama_num_ctx,
        )
        ollama_context = probe.verify_loaded_model()

    if recreate_collection:
        print(f"Recriando collection Qdrant: {collection_name}")
        qdrant.create_collection()

    revision = str(uuid4())
    qdrant.client.update_collection(collection_name, metadata={"sinapi_seed": {
        "revision": revision, "complete": False,
    }})

    if create_payload_indexes:
        _create_payload_indexes(qdrant, collection_name)

    print("Indexando documentos Chain KG (dense + sparse)...")
    qdrant.add_documents(
        documents,
        ids=chain_kg_qdrant_ids(documents),
        normalize_content=True,
    )
    count = qdrant.client.count(collection_name=collection_name, exact=True).count
    embedding_digest = (ollama_context or {}).get("model_digest")
    if dense_provider == "ollama" and not embedding_digest:
        url = dense_base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        try:
            listed = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=10).raise_for_status().json()
            embedding_digest = next((model["digest"] for model in listed["models"]
                                     if model["name"] == dense_model), None)
        except (httpx.HTTPError, KeyError, ValueError):
            pass
    with Path(kg_path).open("rb") as stream:
        kg_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    qdrant.client.update_collection(collection_name, metadata={"sinapi_seed": {
        "revision": revision, "complete": True, "kg_sha256": kg_sha256,
        "provider": dense_provider, "model": dense_model, "model_digest": embedding_digest,
        "dimensions": dense_vector_size, "sparse_model": "Qdrant/bm25",
        "point_count": count, "input_limit": limit, "recreated": recreate_collection,
        **({"ollama_context": ollama_context} if ollama_context is not None else {}),
        **({"bm25_language": bm25_language} if bm25_language is not None else {}),
        **({"bm25_avg_len": bm25_avg_len} if bm25_avg_len is not None else {}),
        **({"bm25_corpus_lengths": length_stats} if length_stats is not None else {}),
    }})
    print(f"Seed concluído. Pontos na collection {collection_name}: {count}")


def _create_payload_indexes(qdrant: QdrantSinapi, collection_name: str) -> None:
    for field in KEYWORD_PAYLOAD_FIELDS:
        _create_payload_index(
            qdrant,
            collection_name,
            field,
            models.PayloadSchemaType.KEYWORD,
        )
    for field in INTEGER_PAYLOAD_FIELDS:
        _create_payload_index(
            qdrant,
            collection_name,
            field,
            models.PayloadSchemaType.INTEGER,
        )


def _create_payload_index(
    qdrant: QdrantSinapi,
    collection_name: str,
    field: str,
    schema: models.PayloadSchemaType,
) -> None:
    try:
        qdrant.client.create_payload_index(
            collection_name=collection_name,
            field_name=field,
            field_schema=schema,
        )
    except Exception as exc:
        print(f"Aviso: não foi possível criar índice para {field}: {exc}")


def _print_sample(documents) -> None:
    sample = documents[0]
    metadata = dict(sample.metadata)
    metadata["composition_items"] = metadata.get("composition_items", [])[:3]
    metadata["attributes"] = dict(list((metadata.get("attributes") or {}).items())[:5])
    print("Exemplo de documento:")
    print(sample.page_content)
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


def _parse_bm25_avg_len(value: str) -> float | Literal["auto"]:
    if value == "auto":
        return value
    try:
        length = float(value)
    except ValueError:
        length = 0
    if not isfinite(length) or length <= 0:
        raise argparse.ArgumentTypeError("Use um comprimento positivo ou 'auto'.")
    return length


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Cria e popula a collection Qdrant dos serviços do Chain KG."
    )
    parser.add_argument("--kg-path", type=Path, default=DEFAULT_KG_PATH)
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument("--qdrant-url", default="http://localhost:6333")
    parser.add_argument("--dense-provider", default="ollama")
    parser.add_argument("--dense-model", default="qwen3-embedding:0.6b")
    parser.add_argument("--dense-vector-size", type=int, default=1024)
    parser.add_argument("--dense-base-url", default=None)
    parser.add_argument("--dense-api-key", default=None)
    parser.add_argument("--ollama-num-ctx", type=int, help="Janela de embeddings em tokens, sem truncamento.")
    parser.add_argument("--bm25-language", choices=["english", "portuguese"])
    parser.add_argument("--bm25-avg-len", type=_parse_bm25_avg_len, help="Referência fixa ou 'auto'.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-recreate", action="store_true")
    parser.add_argument("--no-payload-indexes", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    populate_chain_kg_qdrant(
        kg_path=args.kg_path,
        collection_name=args.collection,
        qdrant_url=args.qdrant_url,
        dense_provider=args.dense_provider,
        dense_model=args.dense_model,
        dense_vector_size=args.dense_vector_size,
        dense_base_url=args.dense_base_url,
        dense_api_key=args.dense_api_key,
        ollama_num_ctx=args.ollama_num_ctx,
        bm25_language=args.bm25_language,
        bm25_avg_len=args.bm25_avg_len,
        recreate_collection=not args.no_recreate,
        create_payload_indexes=not args.no_payload_indexes,
        limit=args.limit,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
