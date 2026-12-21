"""Generate realistic Arabic supplier invoices as PDFs, with their ground truth.

The point is layout variety, not decoration: a real supplier invoice mixes
right-to-left text with left-to-right numbers, sometimes writes amounts in
Arabic-Indic digits, sometimes puts the total on a second page, and almost
always has a VAT line that has to agree with the rate.

    python -m src.make_invoices --count 12
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "invoices"
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")

SUPPLIERS = [
    ("شركة النيل للتوريدات الغذائية", "القاهرة، مدينة نصر"),
    ("مؤسسة الدلتا للتجارة", "طنطا، الغربية"),
    ("شركة الأمل للمواد البلاستيكية", "الإسكندرية، العامرية"),
    ("الشركة المصرية لأدوات المائدة", "كفر الشيخ"),
]

ITEMS = [
    ("سكر أبيض 50 كجم", 1_250),
    ("زيت طعام 20 لتر", 2_100),
    ("دقيق فاخر 25 كجم", 640),
    ("أكواب بلاستيك 1000 قطعة", 480),
    ("مناديل ورقية عبوة 24", 320),
    ("مياه معدنية كرتونة", 95),
    ("شاي ناعم 500 جم", 175),
    ("صلصة طماطم جالون", 410),
]


def arabic_digits(value: str) -> str:
    return value.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def money(value: float, arabic: bool) -> str:
    text = f"{value:,.2f}"
    return arabic_digits(text) if arabic else text


def build_invoice(number: int, rng: random.Random) -> tuple[str, dict]:
    supplier, address = SUPPLIERS[number % len(SUPPLIERS)]
    arabic_numbers = number % 3 == 0
    lines = []
    for _ in range(rng.randint(2, 5)):
        name, price = rng.choice(ITEMS)
        quantity = rng.randint(1, 40)
        lines.append({"item": name, "quantity": quantity, "unit_price": price,
                      "line_total": round(quantity * price, 2)})
    subtotal = round(sum(line["line_total"] for line in lines), 2)
    rate = rng.choice([0.14, 0.14, 0.05])
    vat = round(subtotal * rate, 2)
    total = round(subtotal + vat, 2)
    day = rng.randint(1, 27)
    month = rng.randint(1, 11)
    invoice_date = f"2026-{month:02d}-{day:02d}"
    due_date = f"2026-{month + 1:02d}-{min(day + 14, 28):02d}"

    rows = "\n".join(
        f"<tr><td>{line['item']}</td><td>{money(line['quantity'], arabic_numbers)}</td>"
        f"<td>{money(line['unit_price'], arabic_numbers)}</td>"
        f"<td>{money(line['line_total'], arabic_numbers)}</td></tr>"
        for line in lines
    )
    totals = f"""
      <table class="totals">
        <tr><td>الإجمالي قبل الضريبة</td><td>{money(subtotal, arabic_numbers)}</td></tr>
        <tr><td>ضريبة القيمة المضافة ({int(rate * 100)}%)</td><td>{money(vat, arabic_numbers)}</td></tr>
        <tr class="grand"><td>الإجمالي المستحق</td><td>{money(total, arabic_numbers)}</td></tr>
      </table>"""

    second_page = number % 4 == 1
    page_break = '<div class="page-break"></div>' if second_page else ""
    totals_section = f'{page_break}<h2>ملخص الفاتورة</h2>{totals}' if second_page else totals

    html = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><style>
      @page {{ size: A4; margin: 14mm; }}
      body {{ font-family: 'Noto Naskh Arabic','DejaVu Sans',serif; font-size: 11pt; color:#111; line-height:1.6; }}
      h1 {{ font-size: 15pt; margin: 0 0 2px; }}
      h2 {{ font-size: 12pt; margin: 12px 0 6px; }}
      .head {{ display:flex; justify-content:space-between; border-bottom:1.2px solid #333; padding-bottom:8px; }}
      .meta div {{ margin: 2px 0; }}
      table.items {{ width:100%; border-collapse: collapse; margin-top: 10px; }}
      table.items th, table.items td {{ border:1px solid #888; padding:5px 7px; text-align:right; }}
      table.items th {{ background:#eee; }}
      table.totals {{ width:55%; margin-right:auto; margin-top:10px; border-collapse:collapse; }}
      table.totals td {{ border:1px solid #888; padding:5px 7px; }}
      table.totals tr.grand td {{ font-weight:bold; background:#f2f2f2; }}
      .page-break {{ page-break-before: always; }}
      .foot {{ margin-top:14px; font-size:9pt; color:#444; }}
    </style></head><body>
      <div class="head">
        <div><h1>{supplier}</h1><div>{address}</div></div>
        <div class="meta">
          <div>فاتورة ضريبية رقم: {money(1042 + number, arabic_numbers)}</div>
          <div>تاريخ الفاتورة: {invoice_date}</div>
          <div>تاريخ الاستحقاق: {due_date}</div>
        </div>
      </div>
      <h2>بنود الفاتورة</h2>
      <table class="items">
        <tr><th>الصنف</th><th>الكمية</th><th>سعر الوحدة</th><th>الإجمالي</th></tr>
        {rows}
      </table>
      {totals_section}
      <div class="foot">السداد خلال 14 يوما من تاريخ الفاتورة. الشروط: البضاعة المباعة لا ترد ولا تستبدل بعد 3 أيام.</div>
    </body></html>"""

    truth = {
        "invoice_number": str(1042 + number),
        "supplier": supplier,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "vat_rate": rate,
        "lines": lines,
        "subtotal": subtotal,
        "vat": vat,
        "total": total,
        "arabic_digits": arabic_numbers,
        "total_page": 2 if second_page else 1,
    }
    return html, truth


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()
    if CHROME is None:
        raise SystemExit("headless Chrome not found")

    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    truths = {}
    for number in range(1, args.count + 1):
        html, truth = build_invoice(number, rng)
        name = f"invoice_{number:02d}"
        html_path = OUT / f"{name}.html"
        html_path.write_text(html, encoding="utf-8")
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-sandbox",
                        "--no-pdf-header-footer", "--print-to-pdf-no-header",
                        f"--print-to-pdf={OUT / (name + '.pdf')}", html_path.as_uri()],
                       check=True, capture_output=True)
        truths[name] = truth
    (OUT / "truth.json").write_text(json.dumps(truths, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {args.count} invoices to {OUT}")


if __name__ == "__main__":
    main()
