"""Check that the assistant's model is reachable and understands three sample requests.

    python -m scripts.check_llm
    python -m scripts.check_llm --model qwen2.5:3b --base-url http://localhost:11434/v1

Reads LLM_BASE_URL / LLM_MODEL from backend/.env unless overridden. Fix what it reports, then run the
full scoring once: python -m scripts.eval_assistant --model <your model>
"""
import argparse
import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import date

import httpx

from app.core.config import settings
from app.services.assistant.llm_client import LlmClient, LlmUnavailable, OpenAICompatClient

SAMPLES = [
    ("teacher", "Apply leave for 16 Dec 2026 for personal reasons", "apply_leave"),
    ("teacher", "Swap my period 3 on Monday with Mr. Rao's period 5 on Tuesday permanently", "request_swap"),
    ("principal", "Tell all teachers that the PTM is on Saturday at 10 am", "publish_notice"),
]


async def list_models(base_url: str, timeout: float = 10, transport: httpx.AsyncBaseTransport | None = None) -> list[str] | None:
    """Model names the server offers, or None if it has no /models list. Raises on connection errors."""
    async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        response = await client.get(base_url.rstrip("/") + "/models")
    if response.status_code != 200:
        return None
    try:
        return [m["id"] for m in response.json().get("data", [])]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def has_model(configured: str, available: list[str]) -> bool:
    if configured in available:
        return True
    return ":" not in configured and any(name == f"{configured}:latest" for name in available)


async def run_check(
    model: str, client: LlmClient, models_fn: Callable[[], Awaitable[list[str] | None]]
) -> tuple[int, list[str]]:
    lines: list[str] = []
    try:
        available = await models_fn()
    except httpx.HTTPError:
        return 1, [
            f"Cannot reach the model server at {settings.LLM_BASE_URL}.",
            "  - Is it running? For Ollama: install it from https://ollama.com/download and start it (it runs in the tray).",
            "  - Is LLM_BASE_URL in backend/.env right? Ollama's is http://localhost:11434/v1",
            "  - Backend in Docker and Ollama on your PC? Use http://host.docker.internal:11434/v1",
        ]
    if available is None:
        lines.append("Server reachable (it does not list its models, so I cannot check the name).")
    elif not has_model(model, available):
        return 1, [f"The server is running but does not have '{model}'.", f"  Install it with:  ollama pull {model}",
                   f"  It has: {', '.join(available) or 'nothing yet'}"]
    else:
        lines.append(f"OK  server reachable and '{model}' is installed.")

    wrong = False
    for role, text, expected in SAMPLES:
        started = time.monotonic()
        try:
            got = await client.parse(text, today=date.today(), role=role, draft=None)
        except LlmUnavailable:
            lines += [f"FAIL  no usable answer for: {text}",
                      "  The first request can be slow while the model loads: try again. If it keeps failing, the model may be",
                      "  too small to answer in JSON: try a larger one (see docs/AI_ASSISTANT.md)."]
            return 1, lines
        ok = got.intent == expected
        wrong |= not ok
        lines.append(f"{'OK  ' if ok else 'FAIL'}  {time.monotonic() - started:4.1f}s  {text}  ->  {got.intent}")
    if wrong:
        lines += ["That model misread a sample request. Run the full score to compare models:",
                  f"  python -m scripts.eval_assistant --model {model}"]
        return 1, lines
    lines += ["OK  the model understands the sample requests.", "Now score it properly (a few minutes):",
              f"  python -m scripts.eval_assistant --model {model}"]
    return 0, lines


def main(argv: list[str] | None = None, client: LlmClient | None = None,
         models_fn: Callable[[], Awaitable[list[str] | None]] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=settings.LLM_MODEL)
    parser.add_argument("--base-url", default=settings.LLM_BASE_URL)
    args = parser.parse_args(argv)
    client = client or OpenAICompatClient(base_url=args.base_url, model=args.model, timeout=settings.LLM_TIMEOUT_SECONDS)
    models_fn = models_fn or (lambda: list_models(args.base_url))
    code, lines = asyncio.run(run_check(args.model, client, models_fn))
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
