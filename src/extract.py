"""Read an Arabic invoice PDF and pull out the figures, with the page each came from.

Two things make this hard, and both come from real files rather than tidy samples:

1. Arabic PDF text arrives mangled. Generators write glyphs in visual order, so a
   word can come back reversed; ligatures split; and the same word shows up with
   a different spelling each time (`الإجمالي` / `اإلجمايل` / `االجمالى`). Comparing
   strings therefore fails. Comparing the *multiset of letters* does not: reversal
   and ligature splits do not change which letters a word is made of, so a label
   matches its mangled twin exactly.
2. Labels lie. In Saudi layouts `الإجمالي` is the subtotal and the amount due is
   `الصافي` or `الإجمالي شامل الضريبة`. So each phrase carries a weight, and a line
   that says `غير شامل` or `قبل الضريبة` is never allowed to answer for the total.

When several readings of the same figure exist, the invoice's own arithmetic
(subtotal + VAT = total) decides between them. That rule comes from what an
invoice is, not from any particular file.

    python -m src.extract data/real/inv_a.pdf
"""
from __future__ import annotations

import html
import re
import subprocess
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

BIDI = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
NUMBER = re.compile(r"-?\d[\d,]*\.?\d*")
# Currency words are not content: a figure's row may print "SAR ر.س 1,000.00".
CURRENCY_WORDS = ("ريال", "ريالا", "ريالات", "سعودي", "درهم", "دراهم", "جنيه", "جنيها",
                  "دينار", "دنانير", "هللة", "هلله", "قرش", "فلس", "ر", "س", "د", "ك",
                  "SAR", "AED", "EGP", "USD", "ر.س", "د.ك")
ARABIC = re.compile(r"[\u0600-\u06ff]")
DATE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4}|\d{1,2}/\d{1,2}/\d{4}")

# (phrase, weight). A higher weight means the phrase says more about the role.
LABELS: dict[str, tuple[tuple[str, float], ...]] = {
    "total": (
        ("الإجمالي شامل الضريبة", 5.0),
        ("إجمالي قيمة الفاتورة شامل ضريبة القيمة المضافة", 5.0),
        ("الإجمالي مع الضريبة", 5.0),
        ("إجمالي المبلغ شامل ضريبة القيمة المضافة", 4.0),
        ("الصافي", 4.0),
        ("المبلغ الصافي", 4.5),
        ("صافي الفاتورة", 4.5),
        ("المبلغ المدفوع", 3.5),
        ("المدفوع", 3.0),
        ("إجمالي المبلغ المستحق", 4.0),
        ("المبلغ المستحق", 3.5),
        ("الرصيد المستحق", 4.0),
        ("المجموع الكلي", 3.0),
        ("الإجمالي المستحق", 3.0),
        ("الإجمالي النهائي", 3.0),
        ("المبلغ الإجمالي", 2.5),
        ("الإجمالي", 1.5),
        ("الاجمالي", 1.5),
    ),
    "subtotal": (
        ("المبلغ الخاضع للضريبة", 5.0),
        ("المبلغ الخاضع ضريبة القيمة المضافة", 5.0),
        ("الإجمالي قبل الضريبة", 4.5),
        ("الإجمالي غير شامل الضريبة", 4.5),
        ("المجموع الفرعي", 4.0),
        ("المجموع قبل الضريبة", 4.0),
        ("الإجمالي بدون الضريبة", 4.0),
        ("المبلغ قبل الضريبة", 3.5),
        ("الإجمالي", 1.0),
    ),
    "vat": (
        ("إجمالي مبلغ ضريبة القيمة المضافة", 5.0),
        ("مبلغ ضريبة القيمة المضافة", 4.5),
        ("إجمالي ضريبة القيمة المضافة", 4.5),
        ("مبلغ الضريبة", 3.5),
        ("إجمالي الضريبة", 3.5),
        ("القيمة المضافة", 3.0),
        ("الضريبة", 1.5),
    ),
    "invoice_number": (
        ("رقم الفاتورة", 4.0),
        ("الرقم التسلسلي", 4.0),
        ("رقم المستند", 3.5),
        ("رقم المرجع", 3.0),
        ("الرقم", 1.0),
    ),
    "invoice_date": (
        ("تاريخ إصدار الفاتورة", 5.0),
        ("تاريخ الفاتورة", 4.5),
        ("تاريخ الإصدار", 4.0),
        ("التاريخ", 2.0),
    ),
    "due_date": (
        ("تاريخ الاستحقاق", 4.0),
        ("تاريخ السداد", 4.0),
        ("تاريخ الدفع", 4.0),
    ),
}

# A line that mentions any of these is never the answer for that role.
EXCLUDE: dict[str, tuple[str, ...]] = {
    "total": ("غير شامل", "قبل الضريبة", "بدون الضريبة", "الخاضع للضريبة", "المجموع الفرعي",
              "الخصم", "المتبقي", "باقي"),
    "subtotal": ("شامل الضريبة", "المدفوع", "المستحق", "الصافي"),
    "vat": ("تسجيل", "شامل", "قيمة الفاتورة", "الخاضع", "المبلغ المدفوع"),
    "invoice_number": ("تسجيل", "ضريبي", "المعرفات", "هوية", "المبنى", "البريدي", "الهاتف",
                       "السجل التجاري", "الآيبان", "الايبان"),
    "invoice_date": ("الاستحقاق", "السداد", "الدفع", "التوريد", "الانتهاء"),
    "due_date": (),
}


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(text))
    return BIDI.sub("", text).strip()


def fold(text: str) -> str:
    """Unify the spellings the same word takes across Arabic PDF generators."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text)
    text = (text.replace("ی", "ي").replace("ى", "ي").replace("ک", "ك")
            .replace("ھ", "ه").replace("ة", "ه").replace("ۀ", "ه"))
    return re.sub("[إأآٱ]", "ا", text)


def bag(text: str) -> Counter:
    """The multiset of Arabic letters: unchanged by reversal and by ligature splits."""
    return Counter(ch for ch in fold(text) if ARABIC.match(ch) and ch.isalpha())


def key(word: str) -> tuple[str, ...]:
    """A word's letters, sorted, with the article letters dropped.

    Sorted letters survive reversal and ligature splits; dropping `ا` and `ل`
    survives the article being glued on (`الضريبة` / `للضريبة` / `ضريبة`).
    """
    return tuple(sorted(ch for ch in fold(word) if ARABIC.match(ch) and ch not in "ال"))


def says(line_text: str, phrase: str) -> bool:
    """True when every word of the phrase appears as a word of the line, in any order.

    Word by word, not letter by letter: a whole-line letter count would let
    `المبلغ قبل الضريبة` match a line about `اجمالى مبلغ ضريبة القيمة المضافة`,
    because those letters are all present, just in different words.
    """
    needed = [key(word) for word in phrase.split()]
    needed = [k for k in needed if k]
    if not needed:
        return False
    words = [key(word) for word in line_text.split()]
    pool = [k for k in words if k]
    for want in needed:
        if want in pool:
            pool.remove(want)
            continue
        # Some generators split one word across two boxes ("التار" + "يخ").
        # Only two neighbours that together hold exactly the missing letters
        # count as that word; loose letter counting would let "التوريد" match
        # a line that merely contains those letters in other words.
        joined = None
        for index in range(len(pool) - 1):
            if Counter(pool[index] + pool[index + 1]) == Counter(want):
                joined = index
                break
        if joined is None:
            return False
        del pool[joined:joined + 2]
    return True


def squash(text: str) -> str:
    text = fold(text)
    text = re.sub(r"[^\u0600-\u06ff]", "", text)
    return re.sub("ا+", "ا", text)


CURRENCY_KEYS = {key(word) for word in CURRENCY_WORDS}


def unshaped(word: str) -> str:
    """Chrome writes Arabic glyphs in visual order; extraction hands them back reversed."""
    if ARABIC.match(word) and not word[0].isdigit():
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

    @property
    @property
    def has_arabic(self) -> bool:
        return bool(ARABIC.search(self.text))

    @property
    def has_words(self) -> bool:
        """True when the row says something in Arabic other than the currency.

        A figure's row often carries the currency in Arabic ("SAR ر.س 1,000.00").
        Currency words are not content, so a row that holds only those plus the
        figure is still a value row.
        """
        return any(ARABIC.search(word.text) and key(word.text) not in CURRENCY_KEYS
                   for word in self.words)

    @property
    def x_right(self) -> float:
        return max(word.x for word in self.words)

    def numbers(self) -> list[float]:
        """Numbers on the line, ignoring a tax rate written as a percentage.

        Generators split "%10" into "%" and "10", and write "%14" beside the
        amount as ")%14( 6,542.20". A figure next to a percent sign is a rate
        when the sign carries no digits of its own, or when the figure repeats
        the digits the sign already carries.
        """
        words = sorted(self.words, key=lambda w: -w.x)
        marks = {index for index, word in enumerate(words)
                 if "%" in word.text or "٪" in word.text}
        found = []
        for index, word in enumerate(words):
            if index in marks:
                continue
            neighbours = [words[i] for i in (index - 1, index + 1) if i in marks]
            value = to_number(word.text)
            if value is None:
                continue
            for mark in neighbours:
                inside = re.findall(r"\d+", mark.text)
                if not inside or any(abs(value - float(digits)) < 1e-9 for digits in inside):
                    value = None
                    break
            if value is not None:
                found.append(value)
        return found

    def tokens(self) -> list[str]:
        return [word.text for word in sorted(self.words, key=lambda w: -w.x)]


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


def value_below(lines: list[Line], index: int, gap: float = 34.0) -> Line | None:
    """The figure that belongs to a label printed on its own row.

    Real layouts put the label in one table cell and the figure in the next row
    down. The figure's row holds no Arabic at all, which is what keeps an item
    line ("SAR 113.85 SAR 3.00 33 كتاب") from being mistaken for it.
    """
    label = lines[index]
    for line in lines[index + 1:]:
        if line.page != label.page or line.y - label.y > gap:
            break
        if line.has_words or not line.numbers():
            continue
        return line
    return None


NEGATED = ("غير شامل", "قبل الضريبة", "بدون الضريبة")


def label_weight(text: str, role: str, use_exclude: bool = True) -> float:
    negated = any(says(text, phrase) for phrase in NEGATED)
    for bad in (EXCLUDE[role] if use_exclude else ()):
        # "غير شامل الضريبة" is a subtotal label, so it must not trip the
        # "شامل الضريبة" exclusion when we are looking for the subtotal.
        if role == "subtotal" and negated and says(bad, "شامل الضريبة"):
            continue
        if says(text, bad):
            return 0.0
    best = 0.0
    for phrase, weight in LABELS[role]:
        if says(text, phrase):
            best = max(best, weight)
    return best


def candidates(lines: list[Line], role: str) -> list[tuple[float, float, int, Line]]:
    """(weight, value, page, line) for every reading of a figure in the document."""
    found = []
    for index, line in enumerate(lines):
        weight = label_weight(line.text, role)
        if not weight:
            continue
        numbers = line.numbers()
        if numbers:
            found.append((weight, numbers[0], line.page, line))
            continue
        below = value_below(lines, index)
        if below is not None:
            found.append((weight, below.numbers()[0], below.page, below))
    return found


def reconcile(lines: list[Line]) -> dict:
    """Read total, subtotal and VAT together, and let the arithmetic choose.

    An invoice says subtotal + VAT = total. When the labels disagree about which
    row is which, the triple that adds up is the right reading, and the one with
    the strongest labels wins among those that add up.
    """
    totals = candidates(lines, "total")
    subs = candidates(lines, "subtotal")
    vats = candidates(lines, "vat")
    best = None
    for total in totals:
        for sub in subs:
            for vat in vats:
                if abs(sub[1] + vat[1] - total[1]) <= 0.02:
                    strength = total[0] + sub[0] + vat[0]
                    if best is None or strength > best[0]:
                        best = (strength, total, sub, vat)
    if best:
        return {"total": best[1], "subtotal": best[2], "vat": best[3], "consistent": True}
    def top(rows):
        return max(rows, key=lambda c: c[0]) if rows else None
    return {"total": top(totals), "subtotal": top(subs), "vat": top(vats), "consistent": False}


def pick(lines: list[Line], role: str, prefer_max: bool = False) -> tuple[float | None, int | None]:
    found = candidates(lines, role)
    if not found:
        return None, None
    best = max(found, key=lambda c: (c[0], c[1] if prefer_max else -c[1]))
    return best[1], best[2]


def invoice_id(lines: list[Line], role: str = "invoice_number") -> tuple[str | None, int | None]:
    """Invoice numbers are strings on real invoices: SME00010, SI-2026-0458."""
    best: tuple[float, str, int] | None = None
    for index, line in enumerate(lines):
        weight = label_weight(line.text, role)
        if not weight:
            continue
        rows = [line]
        below = value_below(lines, index)
        if below is not None:
            rows.append(below)
        for row in rows:
            for token in row.tokens():
                token = token.strip(":،,")
                if DATE.fullmatch(token) or not re.search(r"\d", token):
                    continue
                digits = re.sub(r"\D", "", token)
                if len(digits) > 12:  # VAT registration numbers are 15 digits
                    continue
                if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", token):
                    continue
                if best is None or weight > best[0]:
                    best = (weight, token, row.page)
    return (best[1], best[2]) if best else (None, None)


# The word a date sits next to. On a row carrying several dates
# ("الرقم ... التاريخ ... تاريخ التوريد ... تاريخ الاستحقاق ...") the label a
# date belongs to is the one printed beside it, so geometry picks the date.
DATE_ANCHORS = {
    "invoice_date": ("التاريخ", "تاريخ"),
    "due_date": ("الاستحقاق", "السداد", "الدفع"),
}


def anchor_x(line: Line, role: str) -> float | None:
    wanted = [key(anchor) for anchor in DATE_ANCHORS[role]]
    words = sorted(line.words, key=lambda w: -w.x)
    for word in words:
        if key(word.text) in wanted:
            return word.x
    for left, right in zip(words, words[1:]):
        # "التاريخ" printed as "التار" + "يخ"; the pair is the anchor, and the
        # date sits to its left, so the left-hand box is the reference point.
        if Counter(key(left.text) + key(right.text)) in [Counter(w) for w in wanted]:
            return right.x
    return None


def dates_with_x(line: Line) -> list[tuple[str, float]]:
    found = []
    for word in line.words:
        text = word.text.translate(ARABIC_DIGITS)
        match = DATE.search(text)
        if match:
            found.append((match.group(0), word.x))
    return found


def find_date(lines: list[Line], role: str) -> tuple[str | None, int | None]:
    best: tuple[float, str, int] | None = None
    for index, line in enumerate(lines):
        # Dates are decided by which label sits beside them, not by excluding
        # the whole row: one row often carries three dates with three labels.
        weight = label_weight(line.text, role, use_exclude=False)
        if not weight:
            continue
        anchor = anchor_x(line, role)
        if anchor is None and any(says(line.text, bad) for bad in EXCLUDE[role]):
            # A row that only mentions another date ("تاريخ التوريد") must not
            # answer for this one.
            continue
        rows: list[tuple[Line, float | None]] = [(line, anchor)]
        below = value_below(lines, index)
        if below is not None:
            rows.append((below, None))
        for row, near in rows:
            for text, x in dates_with_x(row):
                distance = 0.0 if near is None else abs(x - near)
                score = weight - distance / 10000.0
                if best is None or score > best[0]:
                    best = (score, text, row.page)
    return (best[1], best[2]) if best else (None, None)


def vat_rate(lines: list[Line]) -> int | None:
    for line in lines:
        if not says(line.text, "ضريبة القيمة المضافة") and not says(line.text, "الضريبة"):
            continue
        match = re.search(r"%\s*(\d+)|(\d+)\s*%", line.text.translate(ARABIC_DIGITS))
        if match:
            return int(match.group(1) or match.group(2))
    return None


def extract(path: Path) -> dict:
    words = words_from_pdf(path)
    lines = group_lines(words)
    result: dict = {"file": path.name, "pages": max((w.page for w in words), default=0)}

    reading = reconcile(lines)
    for key in ("total", "subtotal", "vat"):
        found = reading[key]
        result[key] = found[1] if found else None
        result[f"{key}_page"] = found[2] if found else None
    result["arithmetic_consistent"] = reading["consistent"]

    number, number_page = invoice_id(lines)
    result["invoice_number"], result["invoice_number_page"] = number, number_page
    for key in ("invoice_date", "due_date"):
        date, page = find_date(lines, key)
        result[key], result[f"{key}_page"] = date, page

    result["vat_rate"] = vat_rate(lines)
    return result


def main() -> None:
    import json
    import sys
    print(json.dumps(extract(Path(sys.argv[1])), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
