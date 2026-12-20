"""Small GraphDB/RDF4J admin helpers for loading the generated RDF."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import requests

from .kg_store import DEFAULT_KG_PATH


DEFAULT_GRAPHDB_STATEMENTS_ENDPOINT = os.getenv(
    "GRAPHDB_STATEMENTS_ENDPOINT",
    "http://localhost:7200/repositories/sinapi-kg/statements",
)


def upload_ttl(
    ttl_path: str | Path = DEFAULT_KG_PATH,
    *,
    statements_endpoint: str = DEFAULT_GRAPHDB_STATEMENTS_ENDPOINT,
    clear_first: bool = False,
    username: str | None = None,
    password: str | None = None,
    timeout_seconds: int = 120,
) -> None:
    path = Path(ttl_path)
    content_type = "application/ld+json" if path.suffix.lower() == ".jsonld" else "text/turtle"
    auth = None
    username = username or os.getenv("GRAPHDB_USERNAME")
    password = password or os.getenv("GRAPHDB_PASSWORD")
    if username and password:
        auth = (username, password)

    if clear_first:
        clear_response = requests.delete(
            statements_endpoint,
            auth=auth,
            timeout=timeout_seconds,
        )
        clear_response.raise_for_status()

    with path.open("rb") as ttl_file:
        response = requests.post(
            statements_endpoint,
            data=ttl_file,
            headers={"Content-Type": content_type},
            auth=auth,
            timeout=timeout_seconds,
        )
    response.raise_for_status()


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload chain_kg Turtle or JSON-LD to GraphDB")
    parser.add_argument("--rdf", "--ttl", dest="rdf", type=Path, default=DEFAULT_KG_PATH)
    parser.add_argument(
        "--statements-endpoint",
        type=str,
        default=DEFAULT_GRAPHDB_STATEMENTS_ENDPOINT,
    )
    parser.add_argument("--clear-first", action="store_true")
    args = parser.parse_args()

    upload_ttl(
        args.rdf,
        statements_endpoint=args.statements_endpoint,
        clear_first=args.clear_first,
    )
    print(f"Uploaded {args.rdf} to {args.statements_endpoint}")


if __name__ == "__main__":
    main()
