"""Score the reader on the three real sets, and say which numbers were blind.

The blind rounds are the ones that count: the predictions were saved to
reports/*_predictions.json before any page was opened to write the truth.

    python -m src.score_all
"""
from __future__ import annotations

import json
from pathlib import Path

from .extract import extract

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ("total", "subtotal", "vat", "invoice_date", "invoice_number")


def same(got, want) -> bool:
    if got is None and want is None:
        return True
    if got is None or want is None:
        return False
    try:
        return abs(float(str(got).replace(",", "")) - float(str(want).replace(",", ""))) <= 0.02
    except ValueError:
        return str(got).strip() == str(want).strip()


def score(directory: Path, predictions: Path | None) -> dict:
    raw = json.loads((directory / "truth.json").read_text(encoding="utf-8"))
    truth = raw if "filled" in raw else {"filled": raw, "blank": {}}
    frozen = json.loads(predictions.read_text(encoding="utf-8")) if predictions else {}
    rows, hits, checks = [], 0, 0
    for name, want in truth["filled"].items():
        got = frozen.get(name) or extract(directory / name)
        misses = [field for field in FIELDS if not same(got.get(field), want[field])]
        checks += len(FIELDS)
        hits += len(FIELDS) - len(misses)
        rows.append({"file": name, "correct": len(FIELDS) - len(misses), "misses": misses})
    blanks = list(truth.get("blank", {}))
    blank_clean = sum(1 for name in blanks
                      if all((frozen.get(name) or extract(directory / name)).get(field) is None
                             for field in FIELDS))
    return {"invoices": len(truth["filled"]), "checks": checks, "correct": hits,
            "accuracy": round(hits / checks, 3) if checks else None,
            "blank_templates": len(blanks), "blank_templates_returned_nothing": blank_clean,
            "rows": rows}


def main() -> None:
    reports = ROOT / "reports"
    rounds = [
        ("real, used to write the rules", ROOT / "data" / "real", None),
        ("held out, blind round 1", ROOT / "data" / "heldout", reports / "heldout_predictions.json"),
        ("held out, blind round 2", ROOT / "data" / "heldout2", reports / "heldout2_predictions.json"),
    ]
    out = {}
    for label, directory, predictions in rounds:
        out[label] = score(directory, predictions)
        r = out[label]
        print(f"{label}: {r['correct']}/{r['checks']} field checks "
              f"({r['accuracy']}), blank forms returning nothing "
              f"{r['blank_templates_returned_nothing']}/{r['blank_templates']}")
        for row in r["rows"]:
            print(f"   {row['file']:<10} {row['correct']}/5 misses: {', '.join(row['misses']) or '-'}")
    (reports / "all_sets.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                           encoding="utf-8")


if __name__ == "__main__":
    main()
