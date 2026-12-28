"""Preflight archive of a quiescent Qdrant collection, outside candidate retrieval."""

from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import gzip
import json
from pathlib import Path

import httpx
from qdrant_client import QdrantClient
from rdflib import Dataset, Literal, Namespace, RDF

from src.evaluation_kg.benchmark_artifacts import atomic_json, digest_file


def dependencies():
    versions = {}
    for package in ("qdrant-client", "langchain-qdrant", "fastembed", "ollama", "langchain-ollama", "rdflib", "pydantic"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = None
    return versions


def eligible_graph_codes(snapshot: Path, classes: set[str]) -> set[str]:
    graph = Dataset(default_union=True)
    graph.parse(data=gzip.decompress(snapshot.read_bytes()), format="nquads")
    kg = Namespace("https://example.org/sinapi-kg/ontology/")
    eligible = set()
    for subject in graph.subjects(RDF.type, kg.ServicoSinapi, unique=True):
        codes = {str(label).upper() for label in graph.objects(subject, kg.classeSinapiCodigo)}
        for category in graph.objects(subject, kg.pertenceAClasseSinapi):
            codes.update(str(label).upper() for label in graph.objects(category, kg.classeSinapiCodigo))
        if classes.intersection(codes):
            eligible.update(str(value) for value in graph.objects(subject, kg.codigoSinapi) if isinstance(value, Literal))
    return eligible


def scan_points(client, collection):
    offset = None
    while True:
        points, offset = client.scroll(collection_name=collection, limit=128, offset=offset,
                                       with_payload=True, with_vectors=True)
        yield from points
        if offset is None:
            return


def point_bytes(point):
    record = point.model_dump(mode="json")
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def scan_identity(url, collection):
    digest = sha256()
    client = QdrantClient(url=url, prefer_grpc=False)
    try:
        for point in scan_points(client, collection):
            digest.update(point_bytes(point))
    finally:
        client.close()
    return digest.hexdigest()


def archive_collection(
    url: str, collection: str, folder: Path, *, client=None, http=None,
    classes=(), graph_snapshot: Path | None = None, embedding_identity=None,
) -> dict:
    """Save the native snapshot and observed points; call only during preflight."""
    folder.mkdir(parents=True, exist_ok=True)
    client = client or QdrantClient(url=url, prefer_grpc=False)
    http = http or httpx
    before = client.get_collection(collection).model_dump(mode="json")
    snapshot = client.create_snapshot(collection_name=collection, wait=True)
    native = folder / Path(snapshot.name).name
    if not native.name or native.name != snapshot.name:
        raise ValueError("Nome de snapshot inválido")
    working = native.with_suffix(native.suffix + ".part")
    with http.stream("GET", f"{url.rstrip('/')}/collections/{collection}/snapshots/{snapshot.name}", timeout=120) as response:
        response.raise_for_status()
        with working.open("wb") as output:
            for chunk in response.iter_bytes():
                output.write(chunk)
    working.replace(native)

    metadata = set(classes)
    point_archive = folder / "points.jsonl.gz"
    partial = folder / "points.jsonl.gz.part"
    index_codes, eligible = set(), set()
    fingerprint = sha256()
    count = 0
    with gzip.open(partial, "wb", compresslevel=3) as output:
        for point in scan_points(client, collection):
            data = point_bytes(point)
            fingerprint.update(data)
            output.write(data)
            count += 1
            fields = (point.payload or {}).get("metadata") or {}
            code = fields.get("codigo") or fields.get("codigo_sinapi")
            if code is None:
                continue
            code = str(code).strip()
            index_codes.add(code)
            values = fields.get("classe_sinapi") or []
            values = [values] if isinstance(values, str) else values
            if metadata.intersection(str(c).strip().upper() for c in values):
                eligible.add(code)
    partial.replace(point_archive)
    after = client.get_collection(collection).model_dump(mode="json")
    if count != before["points_count"] or before["points_count"] != after["points_count"] or before["config"] != after["config"]:
        raise ValueError("Coleção mudou durante o arquivamento")
    codes = folder / "codes.json"
    reference = eligible_graph_codes(graph_snapshot, metadata) if graph_snapshot is not None else None
    atomic_json(codes, {"all": sorted(index_codes), "eligible_in_index": sorted(eligible),
                        "eligible_in_graph": sorted(reference) if reference is not None else None,
                        "only_in_graph": sorted(reference - eligible) if reference is not None else None,
                        "only_in_index": sorted(eligible - reference) if reference is not None else None})
    report = {
        "collection": collection, "points_count": count, "configuration": before["config"],
        "collection_observation": {key: before.get(key) for key in ("status", "optimizer_status", "segments_count")},
        "qdrant_version": client.info().version, "dependencies": dependencies(),
        "embedding_identity": embedding_identity, "classes": sorted(metadata),
        "archive": {"path": native.name, "sha256": digest_file(native)},
        "points": {"path": point_archive.name, "sha256": digest_file(point_archive),
                   "canonical_scan_sha256": fingerprint.hexdigest()},
        "codes": {"path": codes.name, "sha256": digest_file(codes)},
        "graph_snapshot_sha256": sha256(gzip.decompress(graph_snapshot.read_bytes())).hexdigest()
        if graph_snapshot is not None else None,
        "eligible_codes_match": eligible == reference if reference is not None else None,
        "observed_unchanged": ["configuration", "points_count"],
    }
    atomic_json(folder / "index-archive.json", report)
    return report
