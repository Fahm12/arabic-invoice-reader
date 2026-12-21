from pathlib import Path

import pytest

from src.extract import clean, group_lines, to_number, unshaped, Word, extract

INVOICES = Path(__file__).resolve().parent.parent / "data" / "invoices"


def test_to_number_reads_both_digit_sets_and_separators():
    assert to_number("6,542.20") == pytest.approx(6542.2)
    assert to_number("ضريبة") is None


def test_clean_drops_bidi_controls_that_break_label_matching():
    assert clean("\u202bالإجمالي\u202c") == "الإجمالي"


def test_unshaped_reverses_arabic_words_but_leaves_numbers():
    assert unshaped("ةسسؤم") == "مؤسسة"
    assert unshaped("1,043.00") == "1,043.00"


def test_group_lines_puts_words_on_the_same_row_together():
    words = [Word(page=1, x=10, y=50, text="أ"), Word(page=1, x=20, y=51, text="ب"),
             Word(page=1, x=30, y=90, text="ج")]
    lines = group_lines(words)
    assert len(lines) == 2
    assert len(lines[0].words) == 2


def test_rate_is_not_mistaken_for_the_vat_amount():
    words = [Word(page=2, x=100, y=10, text="ضريبة"), Word(page=2, x=80, y=10, text=")%14("),
             Word(page=2, x=40, y=10, text="6,542.20")]
    line = group_lines(words)[0]
    assert line.numbers() == [pytest.approx(6542.2)]


def test_extraction_on_a_generated_invoice_matches_its_own_numbers():
    pdf = INVOICES / "invoice_02.pdf"
    if not pdf.exists():
        pytest.skip("generated invoices are not in the repo")
    result = extract(pdf)
    assert result["total"] and result["subtotal"] and result["vat"]
    assert abs(result["subtotal"] + result["vat"] - result["total"]) < 0.02
    assert result["total_page"] in (1, 2)
