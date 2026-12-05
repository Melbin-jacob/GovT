# Translator pack (generated: uv run python scripts/handoff.py)

Everything French the hub shows, beside its English, for a translator to review.

| File | What it is |
|---|---|
| `french-text.csv` | 1026 texts: the five catalogs (checks, guidance, titles) and every UI string, generated text and rule label. Opens in Excel. Fill **Translator's French** and **Translator notes** where you change something. |
| `terminology-en-fr.csv` | The terminology list (copy of `data/terminology/terminology-en-fr.csv`). Fill **Translator decision** and **Translator's French**: once filled, they override the French column and the hub checks every text against your choice. |
| `terminology-report.md` | Today's terminology check: 0 failure(s) on Official terms, 12 term(s) with variants to decide (every place listed). |

**French written by** says who wrote each text: the catalog texts are the project owner's
paraphrases (pending verification against the official French); most UI strings were
written by Claude Code and are unverified. Policy wording is never changed in the UI: send
changes to catalog texts back as golden-set CSV edits (column `Contrôle (FR)`, or
`Libellé final convenu` once agreed).

How to send it back: return both CSV files. The project imports your terminology
decisions as they are (`data/terminology/`) and applies text changes through the golden
set and the locale files; `make terminology` then checks every text against your choices.
