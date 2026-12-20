#!/usr/bin/env python3
"""Export unique SINAPI metadata types grouped by Qdrant class."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from urllib.request import Request, urlopen


DEFAULT_OUTPUT = Path(__file__).resolve().parent / "classes_tipos_qdrant.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Exporta metadata.tipo agrupado por metadata.classe no Qdrant."
    )
    parser.add_argument("--url", default="http://localhost:6333")
    parser.add_argument("--collection", default="sinapi")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def scroll_points(url: str, collection: str):
    endpoint = f"{url.rstrip('/')}/collections/{collection}/points/scroll"
    offset = None
    while True:
        body = {"limit": 256, "with_payload": True, "with_vector": False}
        if offset is not None:
            body["offset"] = offset

        request = Request(
            endpoint,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=30) as response:
            result = json.load(response)["result"]

        yield from result["points"]
        offset = result.get("next_page_offset")
        if offset is None:
            break


def main() -> None:
    args = parse_args()
    grouped: dict[str, set[str]] = defaultdict(set)
    point_count = 0

    for point in scroll_points(args.url, args.collection):
        point_count += 1
        metadata = (point.get("payload") or {}).get("metadata") or {}
        classe = metadata.get("classe")
        tipo = metadata.get("tipo")
        if classe and tipo:
            grouped[str(classe).strip()].add(str(tipo).strip())

    output = {
        classe: sorted(tipos)
        for classe, tipos in sorted(grouped.items())
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"{point_count} pontos lidos; {len(output)} classes gravadas em {args.output}"
    )


if __name__ == "__main__":
    main()
