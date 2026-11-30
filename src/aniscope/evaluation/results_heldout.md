# Held-out results

RRF_K = 20 (chosen on the dev queries, unchanged for this run). k = 5 for all metrics.

| Method | Dev Recall@5 | Dev Precision@5 | Dev NDCG@5 | Held-out Recall@5 | Held-out Precision@5 | Held-out NDCG@5 | Held-out NDCG@5 (>= 3 relevant) |
|---|---|---|---|---|---|---|---|
| bm25 | 0.376 | 0.585 | 0.627 | 0.341 | 0.436 | 0.498 | 0.486 |
| semantic | 0.264 | 0.585 | 0.590 | 0.461 | 0.545 | 0.641 | 0.617 |
| hybrid | 0.431 | 0.692 | 0.751 | 0.483 | 0.600 | 0.669 | 0.648 |

- Dev: 13 queries, from `results_k5.csv`. Held-out: 11 scored queries, from `results_heldout_k5.csv`.
- Excluded from all held-out averages: "a girl who disguises herself as a boy" (0 relevant; all methods scored 0 by default). This means no relevant title was retrieved by any method, not that none exists in the database.
- The (>= 3 relevant) column also excludes: "space opera with political intrigue" (10 queries left).
- All held-out labels were made by Claude (`labeled_by = claude`); see `eval_labels_heldout.csv`.
- Held-out queries were not used to choose RRF_K, and nothing was changed after these results were seen.
