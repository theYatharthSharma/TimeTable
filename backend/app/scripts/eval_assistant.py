"""Score a model against the golden phrases before trusting it with the assistant.

Run from backend/ with your .env in place and the model server running:

    python -m scripts.eval_assistant --model llama3.1:8b
    python -m scripts.eval_assistant --model qwen2.5:7b --base-url http://localhost:11434/v1 --limit 40

Each phrase is sent exactly as the app would send it. Every field the model returns is compared with
the expected one; a field the model invents that the user never said counts as a mistake too.
Exit code 0 means every intent scored at least the threshold (default 90%).
"""
import argparse
import asyncio
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.schemas.assistant import ParsedRequest
from app.services.assistant.llm_client import LlmClient, LlmUnavailable, OpenAICompatClient

GOLDEN = Path(__file__).resolve().parents[1] / "tests" / "golden" / "assistant_phrases.jsonl"
FREE_TEXT = {"reason", "notice_title", "notice_body"}  # the model may reword these a little
EXACT_ENUMS = {"intent", "leave_type", "swap_scope", "my_period", "their_period"}


def _norm(value: object) -> str:
    """Lower-case, drop punctuation (but keep the / in 20/12/2026), collapse spaces."""
    return " ".join(re.sub(r"[^\w\s/]", " ", str(value).lower()).split())


def _fields_match(key: str, expected: object, actual: object) -> bool:
    if actual is None:
        return False
    if key in EXACT_ENUMS:
        return expected == actual
    a, b = _norm(expected), _norm(actual)
    if a == b or (a and b and (a in b or b in a)):
        return True
    if key in FREE_TEXT:  # reworded but same words, e.g. dropped "the"
        wa, wb = set(a.split()), set(b.split())
        return bool(wa and wb) and 2 * len(wa & wb) / (len(wa) + len(wb)) >= 0.6
    return False


@dataclass
class CaseScore:
    correct: int
    total: int
    problems: list[str] = field(default_factory=list)

    @property
    def exact(self) -> bool:
        return self.correct == self.total


def score_case(expected: dict, actual: ParsedRequest, text: str = "") -> CaseScore:
    correct, problems = 0, []
    for key, want in expected.items():
        got = getattr(actual, key, None)
        if _fields_match(key, want, got):
            correct += 1
        else:
            problems.append(f"{key}: expected {want!r}, got {got!r}")
    extras = {
        k: v
        for k, v in actual.model_dump(exclude_none=True).items()
        if k not in expected and not (k in FREE_TEXT and _norm(v) in _norm(text))  # restating the user's words is fine
    }
    problems += [f"{k}: invented {v!r}" for k, v in extras.items()]
    return CaseScore(correct, len(expected) + len(extras), problems)


@dataclass
class IntentReport:
    cases: int = 0
    exact_cases: int = 0
    correct: int = 0
    total: int = 0

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


@dataclass
class Report:
    by_intent: dict[str, IntentReport]
    failures: list[tuple[str, list[str]]]
    threshold: float

    @property
    def passed(self) -> bool:
        return bool(self.by_intent) and all(r.accuracy >= self.threshold for r in self.by_intent.values())


def load_cases(path: Path = GOLDEN, limit: int | None = None) -> list[dict]:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit:  # keep a spread of every intent rather than only the first ones
        per = defaultdict(list)
        for c in cases:
            per[c["expected"]["intent"]].append(c)
        share = max(1, limit // len(per))
        cases = [c for group in per.values() for c in group[:share]]
    return cases


async def run_eval(client: LlmClient, cases: list[dict], threshold: float = 0.9, progress=None) -> Report:
    by_intent: dict[str, IntentReport] = defaultdict(IntentReport)
    failures: list[tuple[str, list[str]]] = []
    for i, case in enumerate(cases, 1):
        expected = case["expected"]
        try:
            actual = await client.parse(case["text"], today=date.fromisoformat(case["today"]), role=case["role"], draft=None)
            score = score_case(expected, actual, case["text"])
        except LlmUnavailable:
            score = CaseScore(0, len(expected), ["model unavailable or returned unusable output"])
        r = by_intent[expected["intent"]]
        r.cases += 1
        r.correct += score.correct
        r.total += score.total
        r.exact_cases += score.exact
        if not score.exact:
            failures.append((case["text"], score.problems))
        if progress:
            progress(i, len(cases))
    return Report(dict(by_intent), failures, threshold)


def print_report(report: Report, model: str, show_failures: int = 12) -> None:
    print(f"\nModel: {model}   (pass mark: {report.threshold:.0%} of fields per intent)\n")
    print(f"{'intent':<16}{'cases':>6}{'perfect':>9}{'field accuracy':>16}")
    for intent, r in sorted(report.by_intent.items()):
        mark = "ok" if r.accuracy >= report.threshold else "BELOW PASS MARK"
        print(f"{intent:<16}{r.cases:>6}{r.exact_cases:>9}{r.accuracy:>15.1%}  {mark}")
    if report.failures:
        print(f"\nFirst {min(show_failures, len(report.failures))} imperfect cases:")
        for text, problems in report.failures[:show_failures]:
            print(f"  - {text}")
            for p in problems:
                print(f"      {p}")
    print("\nRESULT:", "PASS - this model can be used." if report.passed else "FAIL - do not use this model yet.")


def main(argv: list[str] | None = None, client: LlmClient | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default=None, help="OpenAI-compatible URL; default LLM_BASE_URL from .env")
    parser.add_argument("--golden", type=Path, default=GOLDEN)
    parser.add_argument("--limit", type=int, default=None, help="quick run: roughly this many phrases")
    parser.add_argument("--threshold", type=float, default=0.9)
    args = parser.parse_args(argv)

    cases = load_cases(args.golden, args.limit)
    client = client or OpenAICompatClient(base_url=args.base_url, model=args.model, timeout=120)
    report = asyncio.run(
        run_eval(client, cases, args.threshold, progress=lambda i, n: print(f"\r{i}/{n}", end="", file=sys.stderr))
    )
    print_report(report, args.model)
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
