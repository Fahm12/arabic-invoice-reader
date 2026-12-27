# Arabic invoice reader

**Built by Fahmy Waleed** · [LinkedIn](https://www.linkedin.com/in/fahmy-waleed/) · [GitHub](https://github.com/Fahm12)

Drop in an Arabic supplier invoice, ask for the figures, get the number and the page it came from: the total, the VAT and its rate, the invoice and due dates, the invoice number. Then the check that matters to an accountant: does the invoice agree with itself, is the VAT the subtotal times the rate, and is the total the subtotal plus the VAT.

Demo: https://fahm12.github.io/arabic-invoice-reader/ — drop a PDF on the page, or press the sample button. It runs in the browser with pdf.js: the file never leaves the machine.

**On real Arabic invoices it had never seen, measured blind: 16 of 20 field checks correct (80%).** The predictions were saved to a file before any page was opened to write the answers. After fixing exactly what those failures showed, the same files score 34 of 35, and that higher number is not evidence, because the fixes were written while looking at the failures.

On 12 generated invoices the same code gets every field right. That number was always flattering: the invoices came from this repo's own generator, built from the same label vocabulary the reader searches for.

**On 12 generated Arabic invoices: every field correct** (total, subtotal, VAT, VAT rate, invoice number, both dates), the page of the total correct, and the arithmetic consistent on 12 of 12. That says the pipeline is right end to end. It does not say it survives a real supplier's layout, which is what the numbers above are for.

## Why Arabic invoices are not just "a PDF with Arabic in it"

Extracting an Arabic invoice is not a parsing problem, it is an ordering problem:

- Chrome writes Arabic glyphs in visual order, so text extraction hands back each word reversed (`ةسسؤم` for `مؤسسة`);
- the text carries bidirectional control characters that sit inside the words and break label matching;
- the reading order of a row flips: the label can come out after its amount, and the VAT rate can come out before the VAT;
- amounts appear in Arabic-Indic digits with Arabic separators in some suppliers, and in Latin digits in others.

So the extractor never trusts text order. It reads word positions from `pdftotext -bbox-layout`, groups words into rows by their y coordinate, reverses shaped Arabic words, strips the bidi controls, and then pairs each label with the number on the same row. The rate written as `(%14)` is excluded from the amounts by looking for the percent sign, which is what stops it being reported as the VAT.

## Real invoices, and how it was measured

Eleven real Arabic documents were collected from public sources, no account needed: ZATCA e-invoicing SDK samples, a real Saudi supplier's simplified tax invoice, published invoice templates from aqiderp, Wafeq, invoicefatura, mini-tax, fotorah, unitedmadac, and three blank forms. Every value was read off the rendered page and typed into a `truth.json` file next to the PDFs.

Two rounds were measured **blind**: the extractor ran first, its output was saved, and only then were the pages opened to write the answers. That is the only way this number means anything.

| round | real invoices | field checks | correct | blank forms returning nothing |
| --- | --- | --- | --- | --- |
| used to write the rules | 7 | 35 | 35 | n/a |
| blind round 1 | 3 | 15 | 13 (86.7%) | 2 of 3 |
| blind round 2 | 1 | 5 | 3 (60%) | 0 of 1 |

**Blind total: 16 of 20 (80%) on four real invoices seen for the first time.** The misses were not random:

- **`الإجمالي` is the subtotal on Saudi invoices.** The amount due is `الصافي`, `الرصيد المستحق`, or `الإجمالي شامل الضريبة`. Reading `الإجمالي` as the total returns a plausible wrong number, which is worse than returning nothing.
- **Labels and values sit on different rows.** In the ZATCA layout the label is one cell and the figure is the next row down, so pairing by line finds nothing at all.
- **One row carries three dates.** `الرقم INV-0001 التاريخ 2026-10-13 تاريخ التوريد 2026-10-10 تاريخ الاستحقاق 2026-11-12` needs geometry, not order: the date that belongs to a label is the one printed beside it.
- **Invoice numbers are not numbers.** `SME00010`, `SI-2026-0458`, `INV-0001`.
- **A blank form invites invented figures.** One blank template produced a VAT amount of 10.00, which is the printed tax rate, and another produced a subtotal of 1.00 from a row number.

What the code does now, all of it general rather than tuned to a file:

- **Words are compared as letter multisets, word by word.** Arabic PDF text comes back reversed, with ligatures split and the same word spelled three ways (`الإجمالي` / `اإلجمايل` / `االجمالى`); sorting a word's letters makes all three identical, and matching word by word keeps `المبلغ قبل الضريبة` from matching a line about `مبلغ ضريبة القيمة المضافة`.
- **A figure can be on the next row.** A row that holds no Arabic except the currency word (`SAR ر.س 1,000.00`) is a figure row for the label above it.
- **The invoice's arithmetic decides.** When labels disagree about which row is which, the reading where subtotal + VAT equals the total wins. That rule comes from what an invoice is, not from any one layout.
- **A percentage is not an amount.** A figure next to a percent sign is a rate unless the sign already carries its own digits.
- **Dates are chosen by position.** The date nearest the label's own words, not the first one on the row.

`python -m src.score_all` prints the three rounds. `python -m src.score_real` scores the seven-invoice set; `python -m src.score` scores the generated one.

**The PDFs are not in this repo.** They are other people's documents, published on their own sites, with no licence that clearly allows copying them here, and a supplier invoice can carry a VAT number and an address that are not mine to republish. What is here instead is `data/manifest.json`: for each file the source URL, the SHA-256 of the exact file that was measured, its page count, a note on its layout, and why it is not redistributed. `python -m src.fetch_real` downloads them and checks every hash, so anyone can reproduce every number without me republishing anyone's invoice. If a source has changed, the script says so instead of measuring a different file and reporting the old number.

## The same thing in the browser

`docs/index.html` repeats the extraction in JavaScript so the page needs no server: pdf.js gives each glyph with its position, the page rebuilds words from the gaps between glyphs, groups rows by their y coordinate, and matches labels with an edit-distance score rather than equality. Three details that only show up in a real browser:

- Arabic arrives one glyph per text item, so joining them with spaces turns `الإجمالي` into `ا ل إ ج م ا ل ي`; the gaps between items are what separate words;
- the lam-alef ligature comes back as separate alef and lam glyphs, so `الإجمالي` can arrive as `االجمالي`; exact matching fails and a similarity score does not;
- date separators arrive as their own items, so `2026-09-03` reads as `2026 - 09 - 03` until the spaces around the dashes are removed.

Verified in Chrome against the sample invoice: total, subtotal, VAT, rate, both dates and the invoice number, each with its page, and both arithmetic checks green.

## What is checked, per invoice

| check | 12 invoices |
| --- | --- |
| total, subtotal, VAT, rate, number | 12 / 12 |
| invoice date and due date | 12 / 12 |
| page the total appears on | 12 / 12 |
| VAT = subtotal × rate and total = subtotal + VAT | 12 / 12 |

`python -m src.score` prints that table; `reports/metrics.json` holds the same numbers.

## Run it

```bash
python -m src.make_invoices --count 12   # write 12 Arabic invoice PDFs plus their truth
python -m src.score                      # extract and score, writes reports/metrics.json
python -m src.extract data/invoices/invoice_01.pdf   # one invoice, as JSON
python -m pytest -q                      # 6 tests
```

## What it does not do yet

- **No real supplier PDFs.** The 12 invoices are generated, with four layouts, two digit systems and a second-page total. A real invoice will bring things this does not: stamps, tables without borders, multi-line item names, scanned pages.
- **No OCR.** A scanned invoice has no text layer, and this reads the text layer only.
- **No line-item reconciliation.** It checks the subtotal against the VAT and the total, not each line against its quantity and unit price. That is the next step, and it is the one that catches a supplier's own arithmetic error.
- **One page layout family.** Contracts are a different shape entirely and are not covered here.
