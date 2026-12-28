"""Apuração offline de tentativas físicas e consumo declarado nos recibos."""

from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path


def measure(folder: Path) -> dict:
    receipts = Counter()
    totals = Counter()
    seen = set()
    anomalies = []
    for path in sorted(folder.glob("**/http/*/*-receipt.json")):
        payload = json.loads(path.read_bytes(), parse_float=Decimal)
        attempt = payload.get("attempt_id") or str(path.relative_to(folder))
        if attempt in seen:
            anomalies.append(str(path.relative_to(folder)))
            continue
        seen.add(attempt)
        receipts["reservations_with_receipt"] += 1
        outcome = payload.get("physical_send_outcome")
        if outcome in {"not_started", "connection_failed"}:
            receipts[f"send_{outcome}"] += 1
            continue
        receipts["physical_attempts"] += 1
        if outcome == "uncertain":
            receipts["send_uncertain"] += 1
        regular = payload.get("http") == 200 and payload.get("finish") == ["stop"] and not payload.get("failure")
        receipts["regular" if regular else "failed_or_unfinished"] += 1
        if (payload.get("original_http", payload.get("http")) == 200 and payload.get("finish") == ["stop"]
                and payload.get("failure") in (None, "invalid_functional_schema")):
            receipts["regular_json_responses"] += 1
        usage = payload.get("usage") or {}
        details = usage.get("completion_tokens_details") or {}
        input_details = usage.get("prompt_tokens_details") or {}
        values = {
            "reported_cost_usd": payload.get("reported_cost_usd", usage.get("cost")),
            "reserved_usd": payload.get("reservation_usd"),
            "budget_charged_usd": payload.get("charged_usd"),
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": details.get("reasoning_tokens"),
            "cached_tokens": input_details.get("cached_tokens"),
            "cache_write_tokens": input_details.get("cache_write_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "duration_seconds": payload.get("elapsed_seconds"),
        }
        for field, value in values.items():
            if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
                receipts[f"{field}_informed"] += 1
                totals[field] += value
    for path in sorted(folder.glob("**/http/*/*-reservation.json")):
        if not path.with_name(path.name.replace("-reservation", "-receipt")).exists():
            receipts["pending_reservations"] += 1
    for path in sorted(folder.glob("**/http/*/reuses.jsonl")):
        with path.open(encoding="utf-8") as stream:
            receipts["logical_reuses"] += sum(1 for line in stream if line.strip())
    return {"counts": dict(receipts), "reported_sums": dict(totals), "duplicate_attempts": anomalies}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("campaign_folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.campaign_folder), indent=2, default=str, ensure_ascii=False))
