"""Score the extractor on generated invoices against their own arithmetic.

Two kinds of number, both checkable by a stranger:

* field accuracy: is the total, the VAT, the rate, the two dates and the number
  the same as the invoice's ground truth, and is the page right;
* arithmetic: does the extracted VAT equal the extracted subtotal times the
  extracted rate, and does the total equal subtotal plus VAT.

    python -m src.score
"""
from __future__ import annotations

import json
from pathlib import Path

from .extract import extract

ROOT = Path(__file__).resolve().parent.parent
INVOICES = ROOT / "data" / "invoices"
REPORTS = ROOT / "reports"

FIELDS = ["invoice_number", "subtotal", "vat", "total", "vat_rate"]


def close(a, b, tolerance: float = 0.02) -> bool:
    if a is None or b is None:
        return False
    try:
        return abs(float(str(a).replace(",", "")) - float(str(b).replace(",", ""))) <= tolerance
    except ValueError:
        return str(a).strip() == str(b).strip()


def main() -> None:
    truth = json.loads((INVOICES / "truth.json").read_text(encoding="utf-8"))
    hits = {field: 0 for field in FIELDS}
    date_hits = 0
    page_hits = 0
    arithmetic_ok = 0
    failures = []
    for name, expected in sorted(truth.items()):
        got = extract(INVOICES / f"{name}.pdf")
        for field in FIELDS:
            want = expected[field]
            if field == "vat_rate":
                want = round(want * 100)
            if close(got.get(field), want):
                hits[field] += 1
        if got.get("invoice_date") == "-".join(reversed(expected["invoice_date"].split("-"))) and \
                got.get("due_date") == "-".join(reversed(expected["due_date"].split("-"))):
            date_hits += 1
        if got.get("total_page") == expected["total_page"]:
            page_hits += 1
        vat_check = close(got.get("vat"), (got.get("subtotal") or 0) * (got.get("vat_rate") or 0) / 100)
        total_check = close(got.get("total"), (got.get("subtotal") or 0) + (got.get("vat") or 0))
        if vat_check and total_check:
            arithmetic_ok += 1
        else:
            failures.append(name)

    total_invoices = len(truth)
    report = {
        "invoices": total_invoices,
        "field_accuracy": {field: round(hits[field] / total_invoices, 3) for field in FIELDS},
        "dates_both_correct": round(date_hits / total_invoices, 3),
        "total_page_correct": round(page_hits / total_invoices, 3),
        "arithmetic_consistent": round(arithmetic_ok / total_invoices, 3),
        "failures": failures,
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "metrics.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
