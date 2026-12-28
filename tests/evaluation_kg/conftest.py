import pytest

from chain_kg.graphdb_store import GraphDBKGStore, graphdb_endpoint_provenance


@pytest.fixture
def graphdb_snapshot(monkeypatch):
    evidence = {
        "kg_snapshot_status": "observed_at_preflight",
        "kg_snapshot_sha256": "a" * 64,
        "kg_snapshot_statements": 1,
        "kg_snapshot_digest_method": "rdf4j-nquads-infer-true-sorted-lines-v1",
    }
    monkeypatch.setattr(
        GraphDBKGStore,
        "snapshot_provenance",
        lambda store, allowed_classes=None: (
            graphdb_endpoint_provenance(store.config.query_endpoint) | evidence
        ),
    )
    return evidence
