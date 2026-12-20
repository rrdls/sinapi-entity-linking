"""Run a fixed OpenRouter model through the final Gemini benchmark design."""
import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import sleep
from types import SimpleNamespace

import httpx
from qdrant_client.http.exceptions import ResponseHandlingException

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "campanha-gemini-20261126"))
import executar as reference
import publicar_lote
import resumo
from orcamento import available_credit

CONFIGS = {
    "nano": dict(key="gpt-5.4-nano", reasoning={"effort": "medium"}, tier="flex",
                 rates={"prompt": .10, "completion": .625}, cap=24.00),
    "qwen": dict(key="qwen3.8-flash", reasoning={"enabled": True, "max_tokens": 4096},
                 rates={"prompt": .15, "completion": .47}, cap=26.80, cache_write=.20),
    "inkling": dict(key="inkling-2-mini", reasoning={"effort": "medium"},
                    rates={"prompt": .15, "completion": .60}, cap=14.00),
}
BASE = reference.ROOT / "dados-locais/campanha-modelos-20261126"
RESERVE = .03
MAX_TOKENS = 8192
ReferenceBudget = reference.Budget
retrieve_once = reference.retrieve


class Transport(reference.Capture):
    def handle_request(self, request):
        for wait_seconds in (0, 15, 30, 60):
            if wait_seconds:
                retry_after = response.headers.get("retry-after", "")
                sleep(max(wait_seconds, min(120, int(retry_after))) if retry_after.isdecimal() else wait_seconds)
                if reference.STOP.is_set():
                    return response
            response = self.send_and_record(request)
            if response.status_code not in (429, 502, 503, 504):
                return response
        return response

    def send_and_record(self, request):
        body = json.loads(request.content)
        assert body["model"] == MODEL_CONFIG["model"]
        assert body["max_tokens"] == MAX_TOKENS
        assert body["reasoning"] == CONFIG["reasoning"]
        assert body.get("service_tier") == CONFIG.get("tier")
        assert body["temperature"] == 0
        if CONFIG.get("tier") == "flex":
            # This reasoning endpoint requires the provider's sampling default.
            del body["temperature"]
            body["provider"]["only"] = ["openai/flex"]
            body["provider"]["allow_fallbacks"] = False
        body["provider"]["max_price"] = CONFIG["rates"]
        body["usage"] = {"include": True}
        digest = sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if self.replay.get(digest):
            path = self.replay[digest][0] if self.reuse_identical else self.replay[digest].pop(0)
            return httpx.Response(200, json=reference.read(path))

        headers = {name: value for name, value in request.headers.items() if name != "content-length"}
        request = httpx.Request(request.method, request.url, headers=headers, json=body, extensions=request.extensions)
        rates = CONFIG["rates"]
        prompt_rate = rates["prompt"] + CONFIG.get("cache_write", 0)
        bound = ((len(request.content) + 4096) * prompt_rate + MAX_TOKENS * rates["completion"]) / 1e6
        while not self.budget.reserve(bound):
            sleep(.25)
        self.tail += 1
        prefix = f"{self.tail:04d}"
        stage = body["response_format"]["json_schema"]["name"]
        reference.atomic_json(self.folder / f"{prefix}-request.json", body)
        reference.atomic_json(self.folder / f"{prefix}-reservation.json", dict(bound=bound, hash=digest, stage=stage))
        charged = bound
        try:
            response = httpx.HTTPTransport.handle_request(self, request)
            response.read()
            try:
                payload = response.json()
            except ValueError:
                payload = {"non_json": response.text}
            usage = payload.get("usage") or {}
            if isinstance(usage.get("cost"), (int, float)) and usage["cost"] >= 0:
                charged = usage["cost"]
            choices = payload.get("choices") or []
            statuses = [choice.get("finish_reason") for choice in choices]
            status = response.status_code
            for choice in choices:
                error = choice.get("error") or {}
                code = error.get("code")
                if choice.get("finish_reason") == "error" and isinstance(code, int) and 400 <= code < 600:
                    status = code
                    response = httpx.Response(code, json={"error": error}, request=request)
                    break
            if status in (400, 401, 402, 403, 404, 422, 429) and not usage:
                charged = 0
            path = self.folder / f"{prefix}-response.json"
            reference.atomic_json(path, payload)
            reference.atomic_json(self.folder / f"{prefix}-receipt.json", dict(
                hash=digest, stage=stage, charged_usd=charged, usage=usage, http=status,
                finish=statuses, provider=payload.get("provider"), response_model=payload.get("model"),
                response_id=payload.get("id"),
            ))
            if self.reuse_identical and status == 200 and statuses == ["stop"]:
                self.replay.setdefault(digest, []).append(path)
            if status in (401, 402, 403, 404):
                reference.STOP.set()
            return response
        finally:
            self.budget.settle(bound, charged)


class Budget(ReferenceBudget):
    def __init__(self, _ignored_cap):
        super().__init__(EFFECTIVE_CAP)


def retrieve_with_retry(text, arm, k):
    for pause in (1, 3, 9):
        try:
            return retrieve_once(text, arm, k)
        except ResponseHandlingException as error:
            if not isinstance(error.source, httpx.TransportError):
                raise
        except httpx.TransportError:
            pass
        sleep(pause)
    return retrieve_once(text, arm, k)


def configure(slug):
    global CONFIG, MODEL_CONFIG
    CONFIG = CONFIGS[slug]
    key = CONFIG["key"]
    MODEL_CONFIG = dict(reference.models.MODELS[key], reasoning=CONFIG["reasoning"], max_output_tokens=MAX_TOKENS)
    if CONFIG.get("tier"):
        MODEL_CONFIG["service_tier"] = CONFIG["tier"]
    reference.models.MODELS[key] = MODEL_CONFIG
    reference.MODEL = key
    reference.WORK = BASE / slug
    reference.EXPERIMENTS = {arm: {k: f"final-20261126-{arm}-k{k}" for k in reference.K}
                             for arm in ("chain-kg", *reference.MODES)}
    reference.RATES = CONFIG["rates"]
    reference.Capture = Transport
    reference.Budget = Budget
    reference.retrieve = retrieve_with_retry
    reference.WORK.mkdir(parents=True, exist_ok=True)
    for module in (publicar_lote, resumo):
        for name in ("MODEL", "WORK", "EXPERIMENTS"):
            setattr(module, name, getattr(reference, name))
        module.HERE = HERE / slug
        module.HERE.mkdir(exist_ok=True)
    for runner in (reference.chain, reference.baseline):
        container = reference.WORK / ("chain-kg" if runner is reference.chain else "baseline")
        runner.RESULTS_DIR = container / "results"
        runner.TRACES_DIR = container / "traces"
    resumo.AUTHORIZED_CAP = CONFIG["cap"]
    resumo.RESERVE = RESERVE


def freeze_setup(workers, budget_cap):
    manifest = dict(
        model=MODEL_CONFIG, configuration=CONFIG, workers=workers,
        pilot_workers=min(workers, 8), pilot_cap_usd=1.25, output_tokens=MAX_TOKENS,
        budget_cap_usd=budget_cap,
        temperature=None if CONFIG.get("tier") == "flex" else 0,
        provider_only=["openai/flex"] if CONFIG.get("tier") == "flex" else None,
        runner_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    path = reference.WORK / "setup.json"
    if path.exists():
        original = reference.read(path)
        operational_fields = {"workers", "pilot_workers", "runner_sha256", "budget_cap_usd"}
        assert all(original[key] == value for key, value in manifest.items() if key not in operational_fields), (
            "A configuração desta execução mudou"
        )
        if original != manifest:
            revision = reference.WORK / f"setup-operacional-{manifest['runner_sha256'][:12]}-{workers}-{budget_cap}.json"
            reference.atomic_json(revision, manifest)
    else:
        reference.atomic_json(path, manifest)


def run(pilot, start, end, workers):
    opts = SimpleNamespace(pilot=pilot, start=start, end=end, workers=workers,
                           arms=list(reference.EXPERIMENTS), cap=CONFIG["cap"])
    reference.main(opts)


def publication(start, end):
    publicar_lote.publish(start, end)
    report = resumo.report_data()
    reference.atomic_json(resumo.HERE / "resumo.json", report)
    lot = publicar_lote.HERE / f"lotes/{start + 1:03d}-{end:03d}.json"
    observed = reference.read(lot)
    return lot, observed["count"].get("success", 0) == observed["expected_outputs"], report


def commit(paths, label):
    files = [str(p.relative_to(reference.ROOT)) for p in paths]
    with (BASE / "git.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        subprocess.run(["git", "add", "--", *files], check=True)
        subprocess.run(["git", "diff", "--cached", "--check", "--", *files], check=True)
        if subprocess.run(["git", "diff", "--cached", "--quiet", "--", *files], check=False).returncode:
            subprocess.run(["git", "commit", "--only", "-m", label, "--", *files], check=True)


def verify_pilot():
    report = resumo.report_data()
    cells = [cell for variants in report["arms"].values() for cell in variants.values()]
    assert len(cells) == 20 and all(cell["successful"] >= 12 and not cell["execution_errors"] for cell in cells)
    return report["budget"]


def run_lots(args):
    pending = list(range(0, 754, 64))
    for _ in range(2):
        remaining = []
        for start in pending:
            end = min(start + 64, 754)
            lot_path = resumo.HERE / f"lotes/{start + 1:03d}-{end:03d}.json"
            if lot_path.exists():
                data = reference.read(lot_path)
                if data["count"].get("success", 0) == data["expected_outputs"]:
                    continue
            for _ in range(2):
                run(False, start, end, args.workers)
                lot, complete, _report = publication(start, end)
                if complete or reference.STOP.is_set():
                    break
            commit([lot, resumo.HERE / "resumo.json"],
                   f"Registra resultados {args.slug} do lote {start + 1:03d}-{end:03d}")
            if reference.STOP.is_set():
                raise RuntimeError(f"Orçamento ou credencial interrompeu {args.slug} no lote {lot.name}")
            if not complete:
                remaining.append(start)
        if not remaining:
            return
        pending = remaining
        print("Lotes pendentes para nova passagem", args.slug, [start + 1 for start in pending], flush=True)
    raise RuntimeError(f"Lotes incompletos para {args.slug}: {[start + 1 for start in pending]}")


def budget_headroom(slug):
    # Read conservative lower bounds before checking the current account balance.
    reserved_elsewhere = 0.0
    for name, config in CONFIGS.items():
        if name == slug:
            continue
        work = BASE / name
        if (work / "campanha-validada.json").exists():
            continue
        charged = sum(reference.read(path)["charged_usd"] for path in (work / "http").glob("*/*-receipt.json"))
        reserved_elsewhere += max(0, config["cap"] - RESERVE - charged)
    return available_credit() - reserved_elsewhere - RESERVE


def main():
    global EFFECTIVE_CAP
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug", choices=CONFIGS)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--inkling-cap", type=float, help="Additional room for Inkling within verified overall credit")
    args = parser.parse_args()
    if args.inkling_cap is not None:
        assert args.slug == "inkling" and not args.preflight
        assert CONFIGS["inkling"]["cap"] <= args.inkling_cap <= 15.55
    configure(args.slug)
    with (reference.WORK / "campaign.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        budget_cap = args.inkling_cap if args.inkling_cap is not None else CONFIG["cap"]
        freeze_setup(args.workers, budget_cap)
        if args.preflight:
            reference.load_plan()
            return
        # Fixed allocations sum to US$ 64.80. Each process owns only its allocation.
        assert sum(c["cap"] for c in CONFIGS.values()) <= 64.82
        old_spend = ReferenceBudget(CONFIG["cap"]).spent
        room = budget_headroom(args.slug) if args.inkling_cap is not None else available_credit() - RESERVE
        if args.inkling_cap is not None:
            assert room > 0, "Saldo reservado aos demais processos"
        EFFECTIVE_CAP = min(budget_cap - RESERVE, old_spend + room)
        resumo.AUTHORIZED_CAP = budget_cap
        stamp = reference.WORK / "piloto-validado.json"
        if not stamp.exists():
            full_cap = EFFECTIVE_CAP
            EFFECTIVE_CAP = min(EFFECTIVE_CAP, 1.25)
            for _ in range(2):
                run(True, 0, 0, min(args.workers, 8))
                try:
                    pilot = verify_pilot()
                except AssertionError:
                    if reference.STOP.is_set():
                        raise
                else:
                    break
            else:
                raise RuntimeError("Piloto não completou as 240 combinações")
            reference.atomic_json(stamp, pilot)
            EFFECTIVE_CAP = full_cap

        run_lots(args)
        report = resumo.report_data()
        assert all(v["successful"] == 754 and not v["execution_errors"] and not v["missing"]
                   for variants in report["arms"].values() for v in variants.values())
        reference.atomic_json(reference.WORK / "campanha-validada.json", report["budget"])
        print("CAMPANHA VALIDADA", args.slug, report["budget"], flush=True)


if __name__ == "__main__":
    main()
