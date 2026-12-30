"""Apply the authorized spend limit without changing the frozen experiment."""
import argparse
import fcntl
import os
from unittest.mock import patch

import httpx

import executar as campaign

AUTHORIZED_CAP = 27.75
RESERVE = .03


class CaptureProviderFailures(campaign.Capture):
    def handle_request(self, request):
        response = super().handle_request(request)
        if response.status_code != 200:
            return response
        try:
            payload = response.json()
        except ValueError:
            return response
        for choice in payload.get("choices") or ():
            error = choice.get("error") or {}
            code = error.get("code")
            if choice.get("finish_reason") == "error" and isinstance(code, int) and 400 <= code < 600:
                # Capture has already recorded the original response and actual cost.
                return httpx.Response(code, json={"error": error}, request=request)
        return response


def credit_account():
    key = os.environ["OPENROUTER_API_KEY"]
    reply = httpx.get(
        "https://openrouter.ai/api/v1/credits",
        headers={"Authorization": f"Bearer {key}"}, timeout=15,
    )
    reply.raise_for_status()
    return reply.json()["data"]


def available_credit():
    account = credit_account()
    return account["total_credits"] - account["total_usage"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    args.pilot = False
    args.arms = list(campaign.EXPERIMENTS)
    args.cap = AUTHORIZED_CAP - RESERVE

    with (campaign.WORK / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        budget = campaign.Budget(args.cap)
        credit = available_credit()
        # If another workload consumed credits, tighten this batch's cap.
        budget.cap = max(budget.spent, min(budget.cap, budget.spent + credit - RESERVE))
        print(f"Saldo OpenRouter US$ {credit:.6f}; teto acumulado do lote US$ {budget.cap:.6f}", flush=True)
        with (patch.object(campaign, "Budget", lambda _initial_cap: budget),
              patch.object(campaign, "Capture", CaptureProviderFailures)):
            campaign.main(args)


if __name__ == "__main__":
    main()
