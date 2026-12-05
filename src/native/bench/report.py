"""Markdown reports, written to ``bench/reports/`` and committed."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from native.bench.calibrate import MAX_RATE, RuleStats, rejected
from native.bench.fetch import ROOT, firefox_checkouts
from native.bench.perturb import Blast, ProbeLocale, ProbePlan, wilson
from native.bench.run import LocaleScore
from native.bench.seeded import RecallStats
from native.bench.split import STRATA
from native.bench.stability import LocaleStability
from native.qa import QA_VERSION

REPORTS = ROOT / "bench" / "reports"


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def _corpus_line() -> str:
    pins = firefox_checkouts()
    return f"Firefox source `{pins['source'].commit[:10]}`, targets `{pins['targets'].commit[:10]}`"


def calibration_report(
    stats: Sequence[RuleStats], totals: dict[str, int], recall: Sequence[RecallStats]
) -> str:
    locales = list(totals)
    by_rule: dict[str, dict[str, RuleStats]] = {}
    for s in stats:
        by_rule.setdefault(s.rule.id, {})[s.locale] = s

    def rate(s: RuleStats) -> str:
        if not s.applicable:
            return "-"
        text = f"{len(s.fired)}/{s.applicable} ({s.rate:.2%})"
        return f"**{text}**" if s.over_limit else text

    rows = [
        (f"`{rule_id}`", cells[locales[0]].rule.severity, *(rate(cells[c]) for c in locales))
        for rule_id, cells in by_rule.items()
    ]
    summary = [
        (c, totals[c], len(rejected(stats, c)), f"{len(rejected(stats, c)) / totals[c]:.3%}")
        for c in locales
    ]
    mutations: dict[str, dict[str, RecallStats]] = {}
    for r in recall:
        mutations.setdefault(r.mutation, {})[r.locale] = r
    recall_rows = [
        (
            name,
            f"`{cells[locales[0]].rule_id}`",
            *(
                f"{cells[c].seeded - len(cells[c].missed)}/{cells[c].seeded}"
                if cells[c].seeded
                else "-"
                for c in locales
            ),
        )
        for name, cells in mutations.items()
    ]
    return "\n".join(
        [
            f"# QA calibration — {QA_VERSION}\n",
            f"{_corpus_line()}.\n",
            "The rules were adjusted on these same references, so the rates below are a fit,"
            " not a held-out measurement.\n",
            "## Human references rejected by at least one error rule\n",
            _table(["Locale", "References", "Rejected", "Rate"], summary),
            "## Firing rate per rule\n",
            "References the rule fires on, out of those it applies to. Bold: an error rule"
            f" over the {MAX_RATE:.0%} limit.\n",
            _table(["Rule", "Severity", *locales], rows),
            "## Seeded errors caught\n",
            "Mechanical damage to human references, caught by the named rule (`seeded.py`)."
            " It says nothing about errors the rules weren't written for.\n",
            _table(["Mutation", "Rule", *locales], recall_rows),
        ]
    )


def run_report(
    suite: str, arm: str, scores: Sequence[LocaleScore], details: dict[str, object]
) -> str:
    def percent(n: int, total: int) -> str:
        return f"{n} ({n / total:.1%})" if total else "-"

    rows = [
        (
            s.locale,
            s.entries,
            f"{s.chrf:.1f}",
            percent(s.first_pass, s.entries),
            percent(s.accepted, s.entries),
        )
        for s in scores
    ]
    strata = [n for n in STRATA if any(n in s.chrf_by_stratum for s in scores)]
    strata_rows = [
        (n, *(f"{s.chrf_by_stratum[n]:.1f}" if n in s.chrf_by_stratum else "-" for s in scores))
        for n in strata
    ]
    rules = sorted({r for s in scores for r in s.rules})
    rule_rows = [(f"`{r}`", *(s.rules.get(r, 0) for s in scores)) for r in rules]
    codes = [s.locale for s in scores]
    errors_left = _table(["Rule", *codes], rule_rows) if rules else "None.\n"
    return "\n".join(
        [
            f"# {suite} — {arm}\n",
            f"{_corpus_line()}; QA `{QA_VERSION}`.\n",
            *(f"- {k}: {v}" for k, v in details.items()),
            "",
            "## Scores\n",
            _table(
                ["Locale", "Entries", "chrF++", "QA pass, first try", "QA pass, after repair"],
                rows,
            ),
            "## chrF++ by stratum\n",
            _table(["Stratum", *codes], strata_rows),
            "## Issues left\n",
            errors_left,
        ]
    )


def stability_report(
    suite: str, arm: str, results: Sequence[LocaleStability], details: dict[str, object]
) -> str:
    samples = len(results[0].scores)
    rows = []
    for r in results:
        low, high = r.chrf_range
        rows.append((
            r.locale,
            r.entries,
            f"{r.identical} ({r.identical / r.entries:.1%})",
            f"{r.pairwise_chrf:.1f}",
            " / ".join(f"{s.chrf:.1f}" for s in r.scores),
            f"{high - low:.1f}",
            " / ".join(str(s.accepted) for s in r.scores),
            r.status_changes,
        ))  # fmt: skip
    return "\n".join(
        [
            f"# {suite} — {arm}, stability over {samples} samples\n",
            f"{_corpus_line()}; QA `{QA_VERSION}`.\n",
            *(f"- {k}: {v}" for k, v in details.items()),
            "",
            "Each sample is an independent draw of every request (its own cache entries);"
            " sample 1 is the normal run.\n",
            _table(
                [
                    "Locale",
                    "Entries",
                    f"Identical in all {samples}",
                    "chrF++ between samples",
                    "chrF++ vs reference, per sample",
                    "Range",
                    "QA pass after repair, per sample",
                    "Pass/fail changes",
                ],
                rows,
            ),
        ]
    )


def blast_report(
    title: str,
    source: str | None,
    blasts: Sequence[Blast],
    fanout: Sequence[tuple[str, int]],
    messages: int,
    details: dict[str, object],
) -> str:
    """``source`` describes where the requests come from; None means the Firefox corpus."""
    rows = [
        (
            f"`{b.name}`",
            b.detail,
            b.edited if b.applicable else "-",
            f"{len(b.rekeyed)} of {b.units}" if b.applicable else "-",
            f"{b.share:.1%}" if b.applicable else "-",
        )
        for b in blasts
    ]
    terms = [(f"`{t}`", n, f"{n / messages:.1%}") for t, n in fanout[:10]] if messages else []
    term_part = (
        ["## Terms by number of messages that reference them\n",
         "Editing a term's definition re-keys every message that references it.\n",
         _table(["Term", "Messages", "Share"], terms)]
        if terms
        else []
    )  # fmt: skip
    return "\n".join(
        [
            f"# {title}\n",
            f"{source or _corpus_line()}.\n",
            *(f"- {k}: {v}" for k, v in details.items()),
            "",
            "Each message is translated in its own request, so its translation is replayed"
            " from the cache unless the request changes. A request is *re-keyed* when an edit"
            " changes its cache key: the cache then has no answer, the model is asked again,"
            " and the new answer is a fresh draw (`native bench stability` measures how far"
            " fresh draws of one unchanged request already differ). Nothing here calls the"
            " model.\n",
            "In a run that translates terms too, a message's prompt contains its terms'"
            " *translations*, which are unknown without calling the model. A term's"
            " translation is assumed to change whenever the term's own request does, so"
            " re-keyed counts that go through a term are upper bounds.\n",
            "## Edits and the requests they re-key\n",
            _table(["Edit", "What changed", "Edited", "Re-keyed", "Share of requests"], rows),
            *term_part,
        ]
    )


def _identical(r: LocaleStability) -> str:
    low, high = wilson(r.identical, r.entries)
    return f"{r.identical} ({r.identical / r.entries:.0%}; {low:.0%} to {high:.0%})"


def perturb_report(
    suite: str,
    arm: str,
    plan: ProbePlan,
    results: Sequence[ProbeLocale],
    details: dict[str, object],
) -> str:
    rows = [
        (
            r.locale,
            r.entries,
            _identical(r.control),
            _identical(r.perturbed),
            f"{r.control.pairwise_chrf:.1f} / {r.perturbed.pairwise_chrf:.1f}",
            f"{r.control.status_changes} / {r.perturbed.status_changes}",
            "separate" if r.separated else "overlap",
        )
        for r in results
    ]
    return "\n".join(
        [
            f"# {suite} — {arm}, perturbation `{plan.probe}`\n",
            f"{_corpus_line()}; QA `{QA_VERSION}`.\n",
            f"- Edit: {plan.detail}",
            f"- Requests changed: {len(plan.entries)} of {plan.total}",
            *(f"- {k}: {v}" for k, v in details.items()),
            "",
            "Only the requests the edit changes are compared; the others replay from the cache"
            " identically. *Unchanged request, new draw* asks the same requests again as an"
            " independent draw: that is the model's own run-to-run noise, the control."
            " *Perturbed request* asks the edited requests. Both are compared with draw 1 of"
            " the unchanged requests. *Identical* is the share of entries whose final FTL is"
            " byte-identical between the two answers, with its 95% Wilson interval. A probe"
            " matters only to the extent that its row is lower than the control's; one draw"
            " per arm, so small differences are noise.\n",
            _table(
                [
                    "Locale",
                    "Entries",
                    "Identical, unchanged request (control)",
                    "Identical, perturbed request",
                    "chrF++ between answers, control / perturbed",
                    "QA pass/fail changes, control / perturbed",
                    "Intervals",
                ],
                rows,
            ),
        ]
    )


def write(name: str, text: str, directory: Path | None = None) -> Path:
    directory = directory or REPORTS
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.md"
    path.write_text(text, encoding="utf-8")
    return path
