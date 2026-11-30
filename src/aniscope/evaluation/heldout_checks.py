"""Two robustness checks on the held-out result. They supplement it and never replace it.

1. Paired bootstrap: how sure can we be that hybrid beats BM25 / semantic on these 11 queries?
2. Label sensitivity: does the result change if the low-confidence labels are set aside?

Reads results_heldout_k5.csv and eval_labels_heldout.csv. No API calls. Does not change
RRF_K, retrieval, queries or labels.

Run:  python src/aniscope/evaluation/heldout_checks.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

from scoring import (load_labels, recall_at_k, precision_at_k, ndcg_at_k,
                     METHODS, MIN_RELEVANT, EVAL_SETS, RRF_K)
from build_pool import method_rankings, load_resources, db_path
from build_pool_heldout import HELDOUT_QUERIES

eval_dir = Path(__file__).resolve().parent
results_path = EVAL_SETS['heldout']['out']
labels_path = EVAL_SETS['heldout']['labels']
md_path = eval_dir / 'results_heldout_checks.md'

SEED = 42             # fixed so the bootstrap gives the same interval every run
N_RESAMPLES = 10_000
K = 5
DEPTH = 10            # ranked lists are fetched 10 deep so dropping a few titles still leaves 5


def paired_bootstrap(per_query, a, b, n=N_RESAMPLES, seed=SEED):
    #resample the queries with replacement many times; each time, average (a - b) over the sample.
    #"paired" means both methods are compared on the same resampled queries
    diffs = (per_query[a] - per_query[b]).to_numpy()
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(diffs), size=(n, len(diffs)))   # n resamples of query positions
    means = diffs[picks].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])               # middle 95% of the resampled means
    return {'observed': diffs.mean(), 'low': low, 'high': high,
            'share_le_0': (means <= 0).mean()}


def load_low_confidence(path):
    #(query, id) pairs whose label was marked low confidence
    df = pd.read_csv(path, encoding='utf-8-sig')
    low = df[df['confidence'].astype(str).str.lower() == 'low']
    return set(zip(low['query'], low['id']))


def score_dropping(resources, labels, drop, k=K):
    #rescore every query, treating the dropped (query, id) pairs as unjudged:
    #remove them from the relevant set AND from each method's ranked list, then take the top k
    rows = []
    for query, filters in HELDOUT_QUERIES:
        dropped = {title_id for q, title_id in drop if q == query}
        relevant = labels.get(query, set()) - dropped
        if not relevant:
            continue   # same rule as scoring.py: 0 relevant means it can't be scored
        rankings = method_rankings(query, filters, resources, n=DEPTH)
        for method in METHODS:
            ranked = [i for i in rankings[method] if i not in dropped]
            rows.append({'query': query, 'method': method, 'n_relevant': len(relevant),
                         'recall': recall_at_k(ranked, relevant, k),
                         'precision': precision_at_k(ranked, relevant, k),
                         'ndcg': ndcg_at_k(ranked, relevant, k)})
    return pd.DataFrame(rows)


def method_means(df):
    return df.groupby('method')[['recall', 'precision', 'ndcg']].mean().reindex(METHODS)


if __name__ == "__main__":
    pd.set_option('display.width', 200)

    # ---- 1. paired bootstrap on the saved per-query NDCG@5 ----
    saved = pd.read_csv(results_path)
    saved = saved[saved['in_average']]
    per_query = saved.pivot(index='query', columns='method', values='ndcg')
    print(f'Paired bootstrap on {len(per_query)} held-out queries, NDCG@5, '
          f'{N_RESAMPLES:,} resamples, seed {SEED}')
    boot = {}
    for other in ['bm25', 'semantic']:
        boot[other] = paired_bootstrap(per_query, 'hybrid', other)
        r = boot[other]
        print(f"  hybrid - {other:8}: observed {r['observed']:+.3f}, "
              f"95% interval [{r['low']:+.3f}, {r['high']:+.3f}], "
              f"resamples <= 0: {r['share_le_0']:.1%}")

    # ---- 2. label sensitivity: set aside low-confidence labels ----
    labels = load_labels(labels_path)
    resources = load_resources(db_path)

    baseline = score_dropping(resources, labels, drop=set())
    #sanity check: with nothing dropped this must match the saved main result exactly
    assert np.allclose(method_means(baseline).to_numpy(),
                       method_means(saved).to_numpy()), 'baseline does not match results_heldout_k5.csv'

    low = load_low_confidence(labels_path)
    sens = score_dropping(resources, labels, drop=low)
    main, alt = method_means(saved), method_means(sens)
    print(f'\nLabel sensitivity: {len(low)} low-confidence labels set aside '
          f'({sum(1 for q, i in low if i in labels.get(q, set()))} of them were relevant)')
    print(pd.DataFrame({'main NDCG@5': main['ndcg'], 'without low-confidence': alt['ndcg']}).round(3))

    # ---- write the summary next to (not in place of) results_heldout.md ----
    lines = [
        '# Held-out robustness checks',
        '',
        f'Supplements `results_heldout.md`; the main result there is unchanged. RRF_K = {RRF_K}.',
        '',
        f'## Paired bootstrap ({len(per_query)} queries, NDCG@5, {N_RESAMPLES:,} resamples, seed {SEED})',
        '',
        '| Comparison | Observed difference | 95% interval | Resamples where hybrid did not win |',
        '|---|---|---|---|',
    ]
    for other in ['bm25', 'semantic']:
        r = boot[other]
        lines.append(f"| hybrid - {other} | {r['observed']:+.3f} | [{r['low']:+.3f}, {r['high']:+.3f}] | "
                     f"{r['share_le_0']:.1%} |")
    lines += [
        '',
        'Queries are resampled with replacement; each resample averages the per-query difference. '
        'The interval is the middle 95% of those averages. With 11 queries this measures how much the '
        'result depends on which queries happened to be chosen; it is not a substitute for more queries.',
        '',
        f'## Label sensitivity (low-confidence labels set aside, {len(low)} rows)',
        '',
        '| Method | Main NDCG@5 | NDCG@5 without low-confidence labels |',
        '|---|---|---|',
    ]
    for m in METHODS:
        lines.append(f"| {m} | {main.loc[m, 'ndcg']:.3f} | {alt.loc[m, 'ndcg']:.3f} |")
    lines += [
        '',
        'Low-confidence titles are treated as unjudged: removed from the relevant set and from each '
        "method's ranked list before taking the top 5. This was run after the main result was seen, "
        'so it is reported next to the main result, not in place of it.',
    ]
    md_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'\nSaved {md_path.name}')
