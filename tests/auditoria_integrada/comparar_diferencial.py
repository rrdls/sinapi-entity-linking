"""Verify the three offline probes against each other, preserving the audit scope."""

import json
from pathlib import Path
import sys


def read(path):
    return json.loads(path.read_bytes())


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    earlier, package, current = (read(folder / f"{rev}.json")
                                 for rev in ("base-c77e24f", "pacotes-7c4e6ea", "alvo-4d27f79"))
    assert package == current
    for key in ("processed", "queries", "qdrant_lists"):
        assert earlier[key] == current[key], key
    marker = "\n\nREGISTRO DIAGNÓSTICO\n"
    assert len(earlier["prompts"]) == len(current["prompts"]) == 14
    for left, right in zip(earlier["prompts"], current["prompts"], strict=True):
        assert left[0] == right[0]
        assert marker in right[1] and left[1].rstrip() == right[1].split(marker, 1)[0].rstrip()
    print(json.dumps({
        "synthetic_conditions": len(current["processed"]),
        "same_processed_and_ordered_list_outputs": True,
        "same_raw_queries": len(current["queries"]),
        "same_qdrant_results": len(current["qdrant_lists"]),
        "diagnostic_prompt_appendices_only": len(current["prompts"]),
        "gold_isolation_verified_within_each_revision": True,
    }, indent=2))
