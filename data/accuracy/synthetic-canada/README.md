# Synthetic cases on the five Canadian frameworks (NOT accuracy evidence)

Milestone 10. Cases for the five golden-set catalogs (`dadm-section6`, `psd`, `aia`,
`gc-ai-strategy`, `gc-ai-principles`), in English and French, with expected verdicts
written by Claude Code (`label_source = synthetic-demo`, NOT human labels). They check that
the harness and the engine handle every framework the same way:

- rule-based checks (shared facts: one fact serves duplicate checks across frameworks);
- applicability by impact level and by condition (`govhub_shared.applicability`);
- roll-up checks (`facts_json` key `rollup`: the linked checks' verdicts, `"*"` for every
  other linked check; a linked check with no verdict counts as not yet assessed);
- judgment checks, with FICTIONAL evidence about fictional systems (`evidence/`) and the
  replies of the scripted fake model (`scripted-replies.toml`, recorded in `recordings/`
  by `scripts/make_synthetic_recordings.py`). Cases 12 and 16 use the same evidence for
  GP-07 and DADM-6.4.1 (one piece of evidence, two linked checks).

Scores are reported per framework and gated by `make accuracy` against `baseline.json`
with `--require-catalogs` (a framework with no case fails the gate). 100 % agreement here
says the pipeline works with scripted replies; it says nothing about a model's accuracy.
