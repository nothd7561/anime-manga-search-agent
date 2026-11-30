# Held-out robustness checks

Supplements `results_heldout.md`; the main result there is unchanged. RRF_K = 20.

## Paired bootstrap (11 queries, NDCG@5, 10,000 resamples, seed 42)

| Comparison | Observed difference | 95% interval | Resamples where hybrid did not win |
|---|---|---|---|
| hybrid - bm25 | +0.171 | [+0.015, +0.336] | 1.3% |
| hybrid - semantic | +0.028 | [-0.126, +0.191] | 37.2% |

Queries are resampled with replacement; each resample averages the per-query difference. The interval is the middle 95% of those averages. With 11 queries this measures how much the result depends on which queries happened to be chosen; it is not a substitute for more queries.

## Label sensitivity (low-confidence labels set aside, 16 rows)

| Method | Main NDCG@5 | NDCG@5 without low-confidence labels |
|---|---|---|
| bm25 | 0.498 | 0.474 |
| semantic | 0.641 | 0.583 |
| hybrid | 0.669 | 0.642 |

Low-confidence titles are treated as unjudged: removed from the relevant set and from each method's ranked list before taking the top 5. This was run after the main result was seen, so it is reported next to the main result, not in place of it.
