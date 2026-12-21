"""Measure the reader on real Arabic PDFs, and on the generated invoices, the same way.

The generated invoices flatter the reader: they are made by the same script that
reads them. Real documents are the test. This script answers two questions with
numbers:

* what share of the Arabic words it extracts are real Arabic words (a vocabulary
  built from an independent Arabic corpus), on real PDFs and on generated ones;
* whether the words come out in reading order or reversed, which is the thing
  that differs between a browser-printed PDF and a real-world one.

    python -m src.measure_real data/real/*.pdf
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

from .extract import BIDI, clean

ROOT = Path(__file__).resolve().parent.parent
VOCAB_SOURCE = Path("/home/sandbox/projects/arabic-docs/data/corpus.jsonl")
REPORTS = ROOT / "reports"
ARABIC = re.compile(r"[\u0600-\u06ff]")


def load_vocabulary() -> set[str]:
    words: set[str] = set()
    if not VOCAB_SOURCE.exists():
        return words
    for line in VOCAB_SOURCE.open(encoding="utf-8"):
        text = json.loads(line)["text"]
        for token in re.findall(r"[\u0600-\u06ff]{3,}", text):
            words.add(fold(token))
    return words


def fold(word: str) -> str:
    word = re.sub(r"[\u064b-\u0652\u0640]", "", word)
    word = re.sub("[إأآٱ]", "ا", word).replace("ى", "ي").replace("ة", "ه")
    return re.sub("ا+", "ا", word)


def raw_words(path: Path) -> list[str]:
    out = subprocess.run(["pdftotext", "-bbox-layout", str(path), "-"],
                         capture_output=True, text=True, check=True).stdout
    root = ElementTree.fromstring(out)
    namespace = {"x": "http://www.w3.org/1999/xhtml"}
    words = []
    for word in root.findall(".//x:word", namespace):
        text = clean(word.text or "")
        if text:
            words.append(text)
    return words


def arabic_tokens(words: list[str]) -> list[str]:
    tokens = []
    for word in words:
        tokens.extend(re.findall(r"[\u0600-\u06ff]{3,}", word))
    return tokens


def known_share(tokens: list[str], vocabulary: set[str]) -> float:
    if not tokens:
        return 0.0
    known = sum(1 for token in tokens if fold(token) in vocabulary)
    return known / len(tokens)


def measure(path: Path, vocabulary: set[str]) -> dict:
    words = raw_words(path)
    tokens = arabic_tokens(words)
    reversed_tokens = [token[::-1] for token in tokens]
    straight = known_share(tokens, vocabulary)
    flipped = known_share(reversed_tokens, vocabulary)
    return {
        "file": path.name,
        "arabic_tokens": len(tokens),
        "known_straight": round(straight, 4),
        "known_reversed": round(flipped, 4),
        "reading_order": "straight" if straight >= flipped else "reversed",
        "best_known_share": round(max(straight, flipped), 4),
    }


def main() -> None:
    paths = [Path(p) for p in sys.argv[1:]]
    vocabulary = load_vocabulary()
    if not vocabulary:
        raise SystemExit("vocabulary missing: run from the arabic-docs corpus")
    rows = [measure(path, vocabulary) for path in paths]
    tokens = sum(row["arabic_tokens"] for row in rows)
    weighted = sum(row["best_known_share"] * row["arabic_tokens"] for row in rows) / max(tokens, 1)
    straight_only = sum(row["known_straight"] * row["arabic_tokens"] for row in rows) / max(tokens, 1)
    report = {
        "vocabulary_words": len(vocabulary),
        "documents": len(rows),
        "arabic_tokens": tokens,
        "known_word_share_best": round(weighted, 4),
        "known_word_share_without_direction_detection": round(straight_only, 4),
        "per_document": rows,
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "real_documents.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                                 encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "per_document"}, ensure_ascii=False, indent=2))
    for row in rows:
        print(f"  {row['file']:<28} tokens {row['arabic_tokens']:>6}  straight {row['known_straight']:.3f}  "
              f"reversed {row['known_reversed']:.3f}  order {row['reading_order']}")


if __name__ == "__main__":
    main()
