# Rule extraction evaluation dataset

`rule_extraction_v1.json` contains **synthetic** cases only. Every sentence is
invented for testing; no real scheme, authority, threshold, date, course or
institution is represented.

Each case supplies one or more page strings and the candidates the deterministic
extractor is expected to produce. Expectations cover:

- all twelve rule categories;
- exact amounts, percentages, ages and calendar dates;
- ambiguous income references, relative deadlines, discretionary language and
  cross-references, which must become `needs_review` without a fabricated value;
- document phrases that must not be mistaken for thresholds;
- prose and embedded instructions that must not produce a rule.

Run it with:

```powershell
cd .\ruletrace\backend
.\.venv\Scripts\Activate.ps1
python -m scripts.evaluate_rule_extraction
```

The harness uses the production extractor and validator, so a failure means the
pipeline changed its behaviour. It reports observed results rather than a curated
score. `pytest tests/test_rule_extraction_eval.py` runs the same dataset.
