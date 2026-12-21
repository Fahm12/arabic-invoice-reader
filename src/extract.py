"""Read an Arabic invoice PDF and pull out the figures, with the page each came from.

The hard part is not parsing: it is that Arabic PDFs mix right-to-left text with
left-to-right numbers, and text extraction returns them in an order that flips
labels and values. So this reads word positions (`pdftotext -bbox-layout`) and
pairs a label with the number on the same line, using geometry instead of text
order.

    python -m src.extract data/invoices/invoice_01.pdf
"""
from __future__ import annotations

import difflib
import html
import re
import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

BIDI = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
NUMBER = re.compile(r"-?\d[\d,]*\.?\d*")

LABELS = {
    "total": ("الإجمالي المستحق", "الاجمالي المستحق", "المجموع الكلي", "الإجمالي النهائي",
              "الإجمالي شامل الضريبة", "الإجمالي مع الضريبة", "المبلغ الإجمالي", "الإجمالي"),
    "subtotal": ("الإجمالي قبل الضريبة", "الاجمالي قبل الضريبة", "المجموع قبل الضريبة"),
    "vat": ("ضريبة القيمة المضافة", "القيمة المضافة", "مبلغ الضريبة"),
    "invoice_date": ("تاريخ الفاتورة", "التاريخ", "تاريخ الإصدار"),
    "due_date": ("تاريخ الاستحقاق", "تاريخ السداد"),
    "invoice_number": ("فاتورة ضريبية رقم", "رقم الفاتورة", "الرقم التسلسلي", "رقم المستند"),
}


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(text))
    return BIDI.sub("", text).strip()


def fold(text: str) -> str:
    """Comparison form: presentation forms folded, diacritics and alef variants unified."""
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text)
    text = re.sub("[إأآٱ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    return re.sub("ا+", "ا", text)


def squash(text: str) -> str:
    text = fold(text)
    text = re.sub(r"[\d\u0660-\u0669.,%()\-]", " ", text)
    return re.sub(r"\s+", "", text)


def unshaped(word: str) -> str:
    """Chrome writes Arabic glyphs in visual order; extraction hands them back reversed."""
    if re.search(r"[\u0600-\u06ff]", word) and not word[0].isdigit():
        return word[::-1]
    return word


def to_number(text: str) -> float | None:
    text = clean(text).translate(ARABIC_DIGITS).replace(",", "")
    match = NUMBER.search(text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


@dataclass
class Word:
    page: int
    x: float
    y: float
    text: str


@dataclass
class Line:
    page: int
    y: float
    words: list[Word] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(word.text for word in sorted(self.words, key=lambda w: -w.x))

    def numbers(self) -> list[float]:
        """Numbers on the line, ignoring the tax rate written as a percentage."""
        found = []
        for word in sorted(self.words, key=lambda w: -w.x):
            if "%" in word.text or "٪" in word.text:
                continue
            value = to_number(word.text)
            if value is not None:
                found.append(value)
        return found


def words_from_pdf(path: Path) -> list[Word]:
    out = subprocess.run(["pdftotext", "-bbox-layout", str(path), "-"],
                         capture_output=True, text=True, check=True).stdout
    root = ElementTree.fromstring(out)
    namespace = {"x": "http://www.w3.org/1999/xhtml"}
    words: list[Word] = []
    for page_number, page in enumerate(root.findall(".//x:page", namespace), start=1):
        for word in page.findall(".//x:word", namespace):
            text = unshaped(clean(word.text or ""))
            if not text:
                continue
            words.append(Word(page=page_number, x=float(word.get("xMax", 0)),
                              y=float(word.get("yMin", 0)), text=text))
    return words


def group_lines(words: list[Word], tolerance: float = 4.0) -> list[Line]:
    lines: list[Line] = []
    for word in sorted(words, key=lambda w: (w.page, w.y)):
        if lines and lines[-1].page == word.page and abs(lines[-1].y - word.y) <= tolerance:
            lines[-1].words.append(word)
        else:
            lines.append(Line(page=word.page, y=word.y, words=[word]))
    return lines


def label_score(line_text: str, labels: tuple[str, ...]) -> float:
    text = squash(line_text)
    if not text:
        return 0.0
    best = 0.0
    for label in labels:
        wanted = squash(label)
        if not wanted:
            continue
        if wanted in text:
            return 1.0 + len(wanted) / 1000
        ratio = difflib.SequenceMatcher(None, text, wanted).ratio()
        best = max(best, ratio + len(wanted) / 1000)
    return best


def find_label_value(lines: list[Line], labels: tuple[str, ...],
                     minimum: float = 0.8, prefer_max: bool = False) -> tuple[float, int] | None:
    best = None
    for line in lines:
        if not line.numbers():
            continue
        score = label_score(line.text, labels)
        if best is None or score > best[0]:
            best = (score, line)
    if best is None or best[0] < minimum:
        return None
    numbers = best[1].numbers()
    return (max(numbers) if prefer_max else numbers[0]), best[1].page


def extract(path: Path) -> dict:
    words = words_from_pdf(path)
    lines = group_lines(words)
    result: dict = {"file": path.name, "pages": max((w.page for w in words), default=0)}
    for key in ("total", "subtotal", "vat", "invoice_number"):
        found = find_label_value(lines, LABELS[key], prefer_max=(key == "vat"))
        result[key] = found[0] if found else None
        result[f"{key}_page"] = found[1] if found else None
    for key in ("invoice_date", "due_date"):
        best = None
        for line in lines:
            score = label_score(line.text, LABELS[key])
            if best is None or score > best[0]:
                best = (score, line)
        if best and best[0] >= 0.8:
            text = re.sub(r"\s*[-/]\s*", "-", best[1].text.translate(ARABIC_DIGITS))
            match = re.search(r"\d{4}-\d{1,2}-\d{1,2}", text) or re.search(r"\d{1,2}-\d{1,2}-\d{4}", text)
            result[key] = match.group(0) if match else None
            result[f"{key}_page"] = best[1].page
    rate = None
    for line in lines:
        if "ضريبة القيمة المضافة" in line.text:
            match = re.search(r"%\s*(\d+)|(\d+)\s*%", line.text.translate(ARABIC_DIGITS))
            if match:
                rate = int(match.group(1) or match.group(2))
            break
    result["vat_rate"] = rate
    return result


def main() -> None:
    import json
    import sys
    path = Path(sys.argv[1])
    print(json.dumps(extract(path), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
