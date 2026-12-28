"""Run the ENIAC Gemini model on the same Chain KG services as the other models."""
import argparse
import json
from threading import Lock
from time import monotonic
from unittest.mock import patch

import httpx

import rodar_inkling_qwen_integral as campaign

exp, diag = campaign.exp, campaign.diag
ARM = "gemini-3.1-flash-lite-low"
MODEL = ("google/gemini-3.1-flash-lite", {"effort": "low"}, .125, .75, None)
WORK = exp.WORK / "gemini-eniac-cache"
REPORT = exp.HERE / "resultado-gemini-eniac-integral.json"
PILOT_REPORT = exp.HERE / "resultado-gemini-eniac-piloto.json"


class CachedTransport(httpx.HTTPTransport):
    """Let one request populate a cold prefix before concurrent requests reuse it."""

    def __init__(self, locks, warm_until):
        super().__init__(retries=1)
        self.locks = locks
        self.warm_until = warm_until

    def cache_usage(self, response):
        return response.json().get("usage") or {}

    def handle_request(self, request):
        content = json.loads(request.content)["messages"][0]["content"]
        if isinstance(content, str):
            return super().handle_request(request)
        prefix = content[0]["text"]
        if self.warm_until.get(prefix, 0) > monotonic():
            return super().handle_request(request)
        with self.locks.setdefault(prefix, Lock()):
            if self.warm_until.get(prefix, 0) <= monotonic():
                start = monotonic()
                response = super().handle_request(request)
                response.read()
                if response.is_success:
                    usage = self.cache_usage(response)
                    details = usage.get("prompt_tokens_details") or {}
                    if details.get("cache_write_tokens"):
                        self.warm_until[prefix] = start + 285
                    elif details.get("cached_tokens"):
                        self.warm_until[prefix] = monotonic() + 15
                    else:
                        # This route can decline short prefixes. Let the other calls proceed.
                        self.warm_until[prefix] = monotonic() + 285
                return response
        return super().handle_request(request)


def cache_catalog_prefix(body):
    if body["response_format"]["json_schema"]["name"] not in (
        "SinapiClassClassificationResult", "FunctionalGroupClassificationResult", "CadernoClassificationResult",
    ):
        return
    message, = body["messages"]
    original = message["content"]
    prefix, separator, suffix = original.partition("Texto do chunk:")
    assert separator
    if len(prefix) < 5000:
        return
    message["content"] = [
        {"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": separator + suffix},
    ]


def configuration(pilot):
    source, original = campaign.fixture()
    historic = exp.load(exp.HERE / "resultado-qwen-4096-integral.json")["models"]["qwen-4096"]["cases"]
    assert {case["id"] for case in historic} == source.keys()
    cases = original["cases"]
    if pilot:
        ranked = sorted(historic, key=lambda case: (
            sum(call["usage"]["prompt_tokens"] for call in case["calls"]), case["id"]))
        chosen = {ranked[int((i + .5) * len(ranked) / 16)]["id"] for i in range(16)}
        cases = [case for case in cases if case["id"] in chosen]
        source = {case["id"]: source[case["id"]] for case in cases}
    manifest = dict(original, models={ARM: list(MODEL)}, cases=cases, service_tier="flex",
                    explicit_cache="class, functional group and caderno prompt prefixes at least 5000 characters")
    return source, manifest


def archive_failed_calls():
    archived = []
    for ledger in (WORK / "casos" / ARM).glob("*/ledger.json"):
        folder = ledger.parent
        result = folder / "resultado.json"
        failure = exp.load(result) if result.exists() else None
        calls = exp.load(ledger)
        index = next((i for i, call in enumerate(calls, 1) if call.get("response_status") != "valid"), None)
        if index is None:
            continue
        prefix, failed = calls[:index - 1], calls[index - 1]
        request = folder / f"{index:02d}-request.json"
        response = folder / f"{index:02d}-response.json"
        assert request.exists()
        assert response.exists() == (failed["state"] == "received")
        attempt = 1 + len(list(folder.glob("interrompida-pela-pausa-retry-*.json")))
        archive = folder / f"interrompida-pela-pausa-retry-{attempt:02d}.json"
        record = dict(index=index, reserved_call=failed, request=exp.load(request), failed_result=failure)
        if response.exists():
            record["response"] = exp.load(response)
        tail = [path for i in range(index + 1, len(calls) + 1)
                for path in (folder / f"{i:02d}-request.json", folder / f"{i:02d}-response.json")
                if path.exists()]
        if tail:
            record["following_calls"] = calls[index:]
            record["following_artifacts"] = {path.name: exp.load(path) for path in tail}
        archived.append((ledger, prefix, response, result, archive, record, tail))
    for ledger, prefix, response, result, archive, record, tail in archived:
        diag.save(archive, record)
        response.unlink(missing_ok=True)
        result.unlink(missing_ok=True)
        for path in tail:
            path.unlink()
        for old in ledger.parent.glob("interrompida-pela-pausa*.json"):
            if exp.load(old)["index"] > record["index"]:
                old.rename(old.with_name(old.name.replace("interrompida-pela-pausa", "historico-apos-falha")))
        diag.save(ledger, prefix)
    print(f"Chamadas com falha preparadas para nova tentativa: {len(archived)}.", flush=True)


def run(mode, budget, workers, recover=False):
    pilot = mode in ("piloto", "resumo-piloto")
    source, manifest = configuration(pilot)
    name = "manifesto-piloto.json" if pilot else "manifesto.json"
    path = WORK / name
    if path.exists():
        assert exp.load(path) == manifest
    else:
        diag.save(path, manifest)
    with (patch.object(campaign, "fixture", lambda: (source, manifest)),
          patch.object(campaign, "MODELS", {ARM: MODEL}),
          patch.object(campaign, "WORK", WORK),
          patch.object(campaign, "REPORT", PILOT_REPORT if pilot else REPORT)):
        if mode == "piloto":
            with patch.object(campaign, "summarize"):
                campaign.execute(budget, workers, (ARM,), service_tier="flex", prepare_body=cache_catalog_prefix)
        elif mode in ("resumo", "resumo-piloto"):
            campaign.summarize((ARM,), manifest_path=path)
        else:
            locks, warm_until = {}, {}
            campaign.execute(budget, workers, (ARM,), service_tier="flex", prepare_body=cache_catalog_prefix,
                             recover=archive_failed_calls if recover else None,
                             transport_factory=lambda: CachedTransport(locks, warm_until))
    report_path = PILOT_REPORT if pilot else REPORT
    if report_path.exists():
        report = exp.load(report_path)
        report["service_tier_requested"] = "flex"
        report["max_output_tokens"] = manifest["output"]
        report["explicit_cache"] = manifest["explicit_cache"]
        diag.save(report_path, report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("piloto", "integral", "resumo", "resumo-piloto"))
    cli.add_argument("--budget", type=float)
    cli.add_argument("--workers", type=int, default=14)
    cli.add_argument("--recover", action="store_true")
    args = cli.parse_args()
    if args.mode in ("piloto", "integral") and (args.budget is None or args.budget <= 0):
        cli.error("a positive budget is required for paid execution")
    if args.recover and args.mode != "integral":
        cli.error("--recover requires integral mode")
    run(args.mode, args.budget, args.workers, recover=args.recover)
