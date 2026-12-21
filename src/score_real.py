"""Score the reader on real Arabic invoices, against values read off the rendered pages.

The truth file was written by opening each PDF, reading the page, and typing the
figures that are printed on it. It is small on purpose: three real invoices are
what could be found in public without an account, and pretending otherwise would
be the same mistake as measuring only on generated data.

    python -m src.score_real
"""
from __future__ import annotations

import json
from pathlib import Path

from .extract import extract

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "data" / "real"
REPORTS = ROOT / "reports"

FIELDS = ("total", "subtotal", "vat", "invoice_date", "invoice_number")


def matches(got, want, field: str) -> bool:
    if got is None or want is None:
        return False
    if field in ("invoice_date",):
        return str(got) == str(want)
    if field == "invoice_number":
        if isinstance(want, str) and not want.replace(".", "").isdigit():
            return str(got).strip() == want
        try:
            return abs(float(got) - float(want)) < 0.02
        except (TypeError, ValueError):
            return False
    try:
        return abs(float(got) - float(want)) < 0.02
    except (TypeError, ValueError):
        return False


def main() -> None:
    truth = json.loads((REAL / "truth.json").read_text(encoding="utf-8"))
    hits = {field: 0 for field in FIELDS}
    rows = []
    for name, expected in truth.items():
        got = extract(REAL / name)
        row = {"file": name, "fields": {}}
        for field in FIELDS:
            ok = matches(got.get(field), expected[field], field)
            row["fields"][field] = {"got": got.get(field), "want": expected[field], "ok": ok}
            hits[field] += 1 if ok else 0
        rows.append(row)
    total_checks = len(truth) * len(FIELDS)
    report = {
        "invoices": len(truth),
        "checks": total_checks,
        "correct": sum(hits.values()),
        "accuracy": round(sum(hits.values()) / total_checks, 3),
        "per_field": {field: round(hits[field] / len(truth), 3) for field in FIELDS},
        "rows": rows,
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "real_invoices.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                               encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=False, indent=2))
    for row in rows:
        bad = [f for f, v in row["fields"].items() if not v["ok"]]
        print(f"  {row['file']:<12} {len(FIELDS) - len(bad)}/{len(FIELDS)}  misses: {', '.join(bad) or '-'}")


if __name__ == "__main__":
    main()
