"""Sidecar evidence for observed GraphDB operations and candidate occurrences."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import gzip
from hashlib import file_digest, sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import uuid4
from weakref import ref

from evidence_persistence import persistence_failed, required_write, sync_directory, sync_file


ACTIVE: ContextVar[RetrievalAudit | None] = ContextVar("retrieval_audit", default=None)
CONTEXT: ContextVar[dict[str, Any] | None] = ContextVar("retrieval_context", default=None)


def json_bytes(value: Any) -> bytes:
    with required_write():
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def store_content(root: Path, data: bytes, kind: str) -> dict[str, Any]:
    """Atomically keep one compressed copy of each exact byte sequence."""
    digest = sha256(data).hexdigest()
    relative = Path("objects") / digest[:2] / f"{digest}.gz"
    target = root / relative
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
            path = Path(temporary.name)
            try:
                with gzip.GzipFile(fileobj=temporary, mode="wb", compresslevel=3, mtime=0, filename="") as compressed:
                    compressed.write(data)
                sync_file(temporary)
                temporary.close()
                path.replace(target)
                sync_directory(target.parent)
            finally:
                path.unlink(missing_ok=True)
    return {"path": relative.as_posix(), "sha256": digest, "bytes": len(data), "kind": kind}


class RetrievalAudit:
    def __init__(self, root: Path, metadata: dict[str, Any]):
        self.root = root
        self.run_id = uuid4().hex
        self.index = 0
        self.event_count = 0
        self.queries: list[str] = []
        self.occurrences = {}
        self.errors: list[str] = []
        self.stream = None
        self.reference = {
            "format": "costlink-retrieval-audit-v1",
            "root": str(root),
            "run_id": self.run_id,
            "events": f"runs/{self.run_id}.jsonl.gz",
            "status": "recording",
        }
        path = root / self.reference["events"]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.stream = gzip.open(path, "xt", encoding="utf-8", compresslevel=3)
            self.emit("run", **metadata)
        except OSError as exc:
            self.problem(exc)

    def problem(self, exc: Exception) -> None:
        persistence_failed()
        name = type(exc).__name__
        if name not in self.errors:
            self.errors.append(name)
        self.reference["status"] = "incomplete"
        self.reference["errors"] = self.errors

    def identify(self) -> str:
        self.index += 1
        return f"{self.run_id}:{self.index}"

    def emit(self, kind: str, **details: Any) -> str:
        event_id = self.identify()
        if self.stream is not None:
            try:
                self.stream.write(json_bytes({
                    "id": event_id, "type": kind, "scope": CONTEXT.get() or {}, **details,
                }).decode("utf-8") + "\n")
                self.stream.flush()
                self.event_count += 1
            except (OSError, TypeError, ValueError) as exc:
                self.problem(exc)
        return event_id

    def content(self, data: bytes, kind: str) -> dict[str, Any] | None:
        try:
            return store_content(self.root, data, kind)
        except OSError as exc:
            self.problem(exc)
            return None

    def occurrence(self, candidate: Any, occurrence_id: str | None = None) -> str:
        known = self.occurrences.get(id(candidate))
        if known is not None and known[0]() is candidate:
            return known[1]
        if occurrence_id is None:
            occurrence_id = self.emit("candidate_without_query_origin", candidate=candidate.model_dump())

        def forget(pointer):
            stored = self.occurrences.get(address)
            if stored is not None and stored[0] is pointer:
                self.occurrences.pop(address, None)

        address = id(candidate)
        self.occurrences[address] = (ref(candidate, forget), occurrence_id)
        return occurrence_id

    def close(self, execution_status: str) -> None:
        self.emit("end", execution_status=execution_status, audit_errors=self.errors)
        if self.stream is not None:
            try:
                self.stream.close()
                with (self.root / self.reference["events"]).open("rb") as source:
                    sync_file(source)
                    sync_directory((self.root / self.reference["events"]).parent)
                    self.reference["sha256"] = file_digest(source, "sha256").hexdigest()
                self.reference["event_count"] = self.event_count
            except OSError as exc:
                self.problem(exc)
        if not self.errors:
            self.reference["status"] = "recorded"
        self.occurrences.clear()


@contextmanager
def audit_run(root: Path, **metadata: Any):
    audit = RetrievalAudit(root, metadata)
    token = ACTIVE.set(audit)
    scope_token = CONTEXT.set(None)
    try:
        yield audit
    except BaseException:
        audit.close("failed")
        raise
    else:
        audit.close("completed")
    finally:
        CONTEXT.reset(scope_token)
        ACTIVE.reset(token)


@contextmanager
def audit_scope(**context: Any):
    if ACTIVE.get() is None:
        yield
        return
    token = CONTEXT.set((CONTEXT.get() or {}) | context)
    try:
        yield
    finally:
        CONTEXT.reset(token)


def retrieval_stage(name: str):
    """Mark the preparation, calls and validation of one pipeline stage."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            audit = ACTIVE.get()
            if audit is None:
                return function(*args, **kwargs)
            with audit_scope(stage=name, stage_id=audit.identify()):
                return function(*args, **kwargs)
        return wrapped
    return decorate


def retrieval_run(function):
    """Bind one journal to all LocalTraceRecorders for a single native run."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        recorders = list((kwargs.get("trace_recorders_by_limit") or {}).values())
        recorder = kwargs.get("trace_recorder")
        if recorder is not None:
            recorders.append(recorder)
        existing = ACTIVE.get()
        if existing is not None:
            for item in recorders:
                item.retrieval_evidence = existing.reference
            return function(*args, **kwargs)
        if not recorders:
            return function(*args, **kwargs)
        first = recorders[0]
        with audit_run(
            first.retrieval_root,
            traces=[r.trace_id for r in recorders],
            service_id=first.metadata.get("chunk_id"),
            model=kwargs.get("model_key", "gpt-5-mini"),
            graph_snapshot=first.metadata.get("kg_snapshot_sha256"),
            limits=kwargs.get("limit_candidates_values") or [kwargs.get("top_k", kwargs.get("limit_candidates", 20))],
            method=kwargs.get("retrieval_mode", "chain-kg"),
            configuration={key: kwargs[key] for key in (
                "functional_group_top_k", "caderno_top_k", "component_top_k", "allowed_sinapi_classes",
                "temperature", "reasoning_effort", "disambiguation_mode", "disambiguation_top_k",
            ) if key in kwargs},
        ) as audit:
            for item in recorders:
                item.retrieval_evidence = audit.reference
            return function(*args, **kwargs)
    return wrapped
