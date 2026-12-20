---
license: other
license_name: upstream-terms-preserved
license_link: LICENSE.md
task_categories:
- tabular-classification
configs:
- config_name: default
  data_files:
  - split: train
    path: extract/public/train.csv
  - split: validation
    path: extract/public/eval.csv
  - split: test
    path: extract/private/holdout.csv
---

<!-- dataset-factory:links -->
**Dataset Factory · v-317125b9d7c3a2f1**

[Dataset website](https://earino.github.io/factory-cwsrf-project-completion-24m/versions/v-317125b9d7c3a2f1/) · [GitHub release](https://github.com/earino/factory-cwsrf-project-completion-24m/releases/tag/v-317125b9d7c3a2f1) · [Hugging Face](https://huggingface.co/datasets/earino/factory-cwsrf-project-completion-24m/tree/v-317125b9d7c3a2f1) · [Catalogue](https://earino.github.io/dataset-factory-site/)

Artifact: 0f83c96c907ffe8bf185db691ec210a8407cb680c89fc61fd8c4d8c581196c9c
<!-- /dataset-factory:links -->

# Will a Clean Water State Revolving Fund project be completed within 24 months of its initial assistance agreement?

Will a CWSRF-funded clean-water infrastructure project reach project completion within 24 months of its initial assistance agreement?

Derived from U.S. Environmental Protection Agency (EPA), Office of Water. This is not its official product.

Prediction time: Initial Agreement Date (INIT_AGREE_DATE), at loan signing and before the project start notice to proceed; all model features are agreement-time fields.

Evaluation scope: `retrospective_research`. Public validation is development data. The downloadable labeled holdout is public; it is not cryptographically sealed. No final holdout benchmark score is claimed.

## Measured baseline

The existing runner was used unchanged on public validation. See `evaluation.json` for rows, controls, per-year results and limitations.

```json
{
  "full_model": {
    "auc": 0.8352156057494867,
    "brier": 0.16858117644390513
  },
  "majority_prior": {
    "auc": 0.5,
    "brier": 0.2491234443193623
  },
  "calendar_identity": {
    "auc": 0.7128486180601749,
    "brier": 0.2501503845502198
  }
}
```

## Limitations

- The map layer includes only projects with usable latitude/longitude; nonpoint-source projects are explicitly underrepresented, so this is a location-available subset of the full CWSRF assistance-agreement report.
- P_END is state-reported and may be missing, planned or revised; 94 rows in the window have P_END earlier than INIT_AGREE_DATE and are excluded as inconsistent. Missing or future P_END is labelled 0, which can misclassify completed-but-unreported projects.
- The extract covers projects active July 1, 2020 through June 30, 2025; it is not a random sample of all CWSRF agreements and excludes projects that started and ended before July 2020.
- Some agreements fund multiple projects or are amendments; the dedupe and linked-agreement exclusions reduce but may not eliminate repeated-project dependence.
- PROJ_POP is an estimate and can be implausibly large for habitat/nonpoint projects (a sample row shows 9,584,002); treat it as a coarse scale variable.
- The 24-month horizon is a fixed policy choice, not a causal estimand; results may differ at 36 or 48 months.
- Current-vintage retrospective extract (data last edited 2026); it does not prove what fields were operationally available at each historical decision date.
- Data are state-reported to EPA; EPA's public-domain designation is relied on for the EPA-published compilation, and only factual tabular fields are used, with no third-party narrative or creative content. Territorial scope is the U.S. states and Puerto Rico present in the layer.
- The ArcGIS layer includes only projects with usable latitude and longitude; projects without coordinates are absent, so this is a location-available subset, not the full CWSRF assistance-agreement report.
- P_END is state-reported and may be missing, planned or revised; 94 rows in the documented window have P_END earlier than INIT_AGREE_DATE and are excluded; missing or future P_END is labelled 0, which can misclassify completed-but-unreported projects.
- The extract covers projects active 2020-07-01 through 2025-06-30 and is a current-vintage snapshot; no full-row historical availability ledger exists, so training_label_timing is unverified.
- Some agreements fund multiple projects or are amendments; dedupe and linked-agreement exclusions reduce but may not eliminate repeated-project dependence.
- PROJ_POP is an estimate and can be implausibly large for habitat/nonpoint projects; treat it as a coarse scale variable.
- No publisher publication lag or reporting period was observed for this administrative extract; timing period and lag are null and observations are empty, which is not a zero-day publication claim.
- Data are state-reported to EPA; EPA public-domain designation is relied on for the EPA-published compilation, and only factual tabular fields are used.
- No uncertainty interval; observed differences do not establish universal headroom

## Loading and reproduction

Verify all downloaded files with `verify_dataset.py`. CSV splits live under `extract/`; `meta.json` declares the target and identifiers. `MANIFEST.json` binds data, source snapshot, code and measured evidence.

To reconstruct without network source drift, extract `source-snapshot.tar.gz` into a new cache directory, install `reproduction/requirements.txt` in an isolated Python environment, then run `python reproduction/dataset_run.py --output NEW_EMPTY_DIRECTORY --source-cache CACHE_DIRECTORY`. Compare the qualification artifact digest with this manifest. This performs full validation and baseline evaluation and may need worker resources.

See `LICENSE.md` for source terms and preserved attribution.
