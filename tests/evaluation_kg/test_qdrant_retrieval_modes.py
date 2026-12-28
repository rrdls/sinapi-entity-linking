import pytest
from types import SimpleNamespace
from langchain_core.embeddings import Embeddings
from langchain_qdrant import SparseEmbeddings, SparseVector
from qdrant_client import QdrantClient, models

from sinapi import qdrant_simple


class Dense(Embeddings):
    def __init__(self):
        self.queries = []

    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text):
        self.queries.append(text)
        return [1.0, 0.0]


class Lexical(SparseEmbeddings):
    def __init__(self):
        self.queries = []

    def embed_documents(self, texts):
        return [SparseVector(indices=[7], values=[1.0]) for _ in texts]

    def embed_query(self, text):
        self.queries.append(text)
        return SparseVector(indices=[7], values=[1.0])


@pytest.mark.parametrize(
    ("mode", "dense_used", "lexical_used"),
    [("dense", True, False), ("sparse", False, True), ("hybrid", True, True)],
)
def test_named_vectors_route_each_mode_on_a_single_collection(monkeypatch, mode, dense_used, lexical_used):
    client = QdrantClient(":memory:")
    dense, lexical = Dense(), Lexical()
    monkeypatch.setattr(qdrant_simple, "QdrantClient", lambda **_: client)
    monkeypatch.setattr(qdrant_simple, "FastEmbedSparse", lambda **_: lexical)
    index = qdrant_simple.QdrantSinapi(
        dense_provider="test", dense_model="test", dense_size=2, dense_embeddings=dense,
    )
    index.create_collection()
    assert client.get_collection("sinapi").config.params.sparse_vectors["sparse"].modifier == models.Modifier.IDF
    client.upsert("sinapi", [
        models.PointStruct(
            id=1, vector={"dense": [1.0, 0.0], "sparse": models.SparseVector(indices=[7], values=[1.0])},
            payload={"page_content": "SIFAO", "metadata": {"codigo_sinapi": "A", "classe_sinapi": "INHI"}},
        ),
        models.PointStruct(
            id=2, vector={"dense": [1.0, 0.0], "sparse": models.SparseVector(indices=[7], values=[1.0])},
            payload={"page_content": "OTRO", "metadata": {"codigo_sinapi": "B", "classe_sinapi": "PISO"}},
        ),
    ])
    docs = index.similarity_search("SIFÃO", k=5, mode=mode, metadata_any_filters=[("classe_sinapi", "INHI")])
    assert [doc.metadata["codigo_sinapi"] for doc in docs] == ["A"]
    assert dense.queries == (["SIFAO"] if dense_used else [])
    assert lexical.queries == (["SIFAO"] if lexical_used else [])


def test_hybrid_sorts_the_full_fusion_before_cutting(monkeypatch):
    points = [
        SimpleNamespace(
            id=point_id, score=score,
            payload={"metadata": {"codigo": code}, "page_content": code},
        )
        for point_id, code, score in (
            ("f0000000-0000-5000-8000-000000000000", "99999", 0.5),
            ("10000000-0000-5000-8000-000000000000", "95002", 1 / 11),
            ("20000000-0000-5000-8000-000000000000", "103913", 1 / 11),
        )
    ]

    def query_points(**kwargs):
        assert [prefetch.limit for prefetch in kwargs["prefetch"]] == [4, 4]
        assert kwargs["limit"] == 8
        points.reverse()
        return SimpleNamespace(points=points)

    monkeypatch.setattr(qdrant_simple, "QdrantClient", lambda **_: SimpleNamespace(
        query_points=query_points,
        get_collection=lambda _: SimpleNamespace(config=SimpleNamespace(metadata=None)),
    ))
    monkeypatch.setattr(qdrant_simple, "FastEmbedSparse", lambda **_: Lexical())
    index = qdrant_simple.QdrantSinapi(
        dense_provider="test", dense_model="test", dense_size=2, dense_embeddings=Dense(),
    )
    for _ in range(2):
        docs = index.similarity_search("texto", k=2, mode="hybrid")
        assert [doc.metadata["codigo"] for doc in docs] == ["99999", "95002"]


def test_query_uses_the_bm25_configuration_registered_during_seeding(monkeypatch):
    client = QdrantClient(":memory:")
    initialized = []
    monkeypatch.setattr(qdrant_simple, "QdrantClient", lambda **_: client)

    def sparse(**kwargs):
        initialized.append((kwargs["language"], kwargs["avg_len"]))
        return Lexical()

    monkeypatch.setattr(qdrant_simple, "FastEmbedSparse", sparse)
    index = qdrant_simple.QdrantSinapi(
        dense_provider="test", dense_model="test", dense_size=2, dense_embeddings=Dense(),
    )
    index.create_collection()
    client.update_collection("sinapi", metadata={
        "sinapi_seed": {
            "complete": True, "bm25_language": "portuguese", "bm25_avg_len": 19.75,
        },
    })
    index.similarity_search("tubulação", k=5, mode="sparse")
    assert initialized == [("english", 256), ("portuguese", 19.75)]


def test_query_keeps_the_server_default_when_the_index_only_observed_it(monkeypatch):
    client = QdrantClient(":memory:")
    dense = Dense()
    windows = []

    def dense_factory(**kwargs):
        windows.append(kwargs["ollama_num_ctx"])
        return dense, 2

    monkeypatch.setattr(qdrant_simple, "QdrantClient", lambda **_: client)
    monkeypatch.setattr(qdrant_simple, "build_dense_embeddings", dense_factory)
    monkeypatch.setattr(qdrant_simple, "FastEmbedSparse", lambda **_: Lexical())
    index = qdrant_simple.QdrantSinapi(dense_provider="ollama", dense_model="test", dense_size=2)
    index.create_collection()
    client.update_collection("sinapi", metadata={"sinapi_seed": {
        "complete": True, "model": "test", "dimensions": 2,
        "ollama_context": {"num_ctx": None, "context_length": 8192},
    }})
    index.similarity_search("tubulação", mode="dense")
    assert windows == [None]
    assert dense.queries == ["tubulacao"]
