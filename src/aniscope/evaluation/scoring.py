import argparse
import math
import pandas as pd
from pathlib import Path

from build_pool import EVAL_QUERIES, method_rankings, load_resources, db_path
from build_pool_heldout import HELDOUT_QUERIES
from aniscope.retrieval.hybrid import RRF_K

eval_dir = Path(__file__).resolve().parent
labels_path = eval_dir / 'eval_labels_full.csv'
csv_path = eval_dir / 'eval_labels_full.csv'

# which labels file, query list and output file each evaluation set uses
EVAL_SETS = {
    'dev':     {'labels': eval_dir / 'eval_labels_full.csv',
                'queries': EVAL_QUERIES,
                'out': eval_dir / 'results_k5.csv'},
    'heldout': {'labels': eval_dir / 'eval_labels_heldout.csv',
                'queries': HELDOUT_QUERIES,
                'out': eval_dir / 'results_heldout_k5.csv'},
}
MIN_RELEVANT = 3   # queries with fewer relevant titles than this are too thin to read on their own
ZERO_NOTE = '0 relevant, all methods scored 0 by default, excluded from averages'

def load_labels(csv_path: Path):
    #load the csv of answers into a dictionary with query as the key and relevant title_ids as the value

    labels = {} #Initialize a dictionary to store results
    
    df = pd.read_csv(csv_path, encoding='utf-8-sig')
    df = df[df['relevant'] == 1]
    #filter to rows only with relevant titles

    for query, title_id in zip(df['query'], df['id']):
        labels.setdefault(query, set())
        #initialize an empty set if its not created yet

        labels[query].add(title_id)
        #add the title id to the set for that query

    return labels

def recall_at_k(ranked_ids, relevant_ids, k: int):

    numerator = 0
    denominator = len(relevant_ids)

    for title_ids in ranked_ids[:k]:
        if title_ids in relevant_ids:
            numerator += 1
    if len(relevant_ids) == 0:
        return None
    else:
        recall = numerator / denominator
        return recall


def precision_at_k(ranked_ids, relevant_ids, k: int):
    numerator = 0

    for title_ids in ranked_ids[:k]:
        if title_ids in relevant_ids:
            numerator += 1

    precision = numerator / k
    return precision


def ndcg_at_k(ranked_ids, relevant_ids, k: int):
    #rewards relevant titles more the higher up they are ranked (rank 1 counts the most)

    if len(relevant_ids) == 0:
        return None

    dcg = 0
    for rank, title_ids in enumerate(ranked_ids[:k], start=1):
        if title_ids in relevant_ids:
            dcg += 1 / math.log2(rank + 1)
            #a hit at rank 1 adds 1, at rank 2 adds 0.63, at rank 5 adds 0.39

    ideal_dcg = 0
    for rank in range(1, min(len(relevant_ids), k) + 1):
        ideal_dcg += 1 / math.log2(rank + 1)
        #best possible score: every top slot filled with a relevant title

    ndcg = dcg / ideal_dcg
    return ndcg

METHODS = ['bm25', 'semantic', 'hybrid']

def score_methods(resources, labels, k=5, queries=EVAL_QUERIES):
    rows = []
    for query, filters in queries:
        relevant = labels.get(query, set())
        if not relevant:
            continue   # nothing to score against, so skip rather than count it as 0

        rankings = method_rankings(query, filters, resources, n=k)

        for method in METHODS:
            ranked = rankings[method]
            rows.append({
                'query': query,
                'method': method,
                'recall': recall_at_k(ranked, relevant, k),
                'precision': precision_at_k(ranked, relevant, k),
                'ndcg': ndcg_at_k(ranked, relevant, k),
            })
    return pd.DataFrame(rows)


def add_zero_relevant_rows(results, queries, labels):
    #queries with no relevant labels can't be scored (recall and NDCG divide by zero),
    #so record them as 0 for every method, marked as not in the averages, instead of dropping them silently
    results = results.copy()
    results['n_relevant'] = results['query'].map(lambda q: len(labels.get(q, set())))
    results['in_average'] = True
    results['note'] = ''

    zero = [query for query, _ in queries if not labels.get(query)]
    extra = [{'query': q, 'method': m, 'recall': 0.0, 'precision': 0.0, 'ndcg': 0.0,
              'n_relevant': 0, 'in_average': False, 'note': ZERO_NOTE}
             for q in zero for m in METHODS]
    return pd.concat([results, pd.DataFrame(extra)], ignore_index=True), zero


def averages(results):
    #mean of each metric per method, over the queries that count toward the average
    scored = results[results['in_average']]
    return scored.groupby('method')[['recall', 'precision', 'ndcg']].mean().reindex(METHODS)


def win_loss_tie(results, a='hybrid', b='bm25', metric='ndcg'):
    #compare two methods query by query: does a score higher, lower, or the same as b?
    scored = results[results['in_average']]
    wide = scored.pivot(index='query', columns='method', values=metric)
    diff = wide[a] - wide[b]
    outcome = diff.apply(lambda d: 'win' if d > 1e-9 else ('loss' if d < -1e-9 else 'tie'))
    table = pd.DataFrame({a: wide[a], b: wide[b], 'diff': diff, 'outcome': outcome})
    return table, outcome.value_counts().reindex(['win', 'loss', 'tie'], fill_value=0)


def write_results_md(path, dev_csv, heldout_results, zero, thin):
    #short summary: dev averages next to held-out averages, with the caveats written down
    dev = pd.read_csv(dev_csv)
    dev_avg = dev.groupby('method')[['recall', 'precision', 'ndcg']].mean().reindex(METHODS)
    held_avg = averages(heldout_results)
    held_thick = averages(heldout_results[~heldout_results['query'].isin(thin)])

    n_dev = dev['query'].nunique()
    n_held = heldout_results.loc[heldout_results['in_average'], 'query'].nunique()
    n_thick = n_held - len(thin)

    lines = [
        '# Held-out results',
        '',
        f'RRF_K = {RRF_K} (chosen on the dev queries, unchanged for this run). k = 5 for all metrics.',
        '',
        f'| Method | Dev Recall@5 | Dev Precision@5 | Dev NDCG@5 | Held-out Recall@5 | Held-out Precision@5 | Held-out NDCG@5 | Held-out NDCG@5 (>= {MIN_RELEVANT} relevant) |',
        '|---|---|---|---|---|---|---|---|',
    ]
    for m in METHODS:
        lines.append(f'| {m} | {dev_avg.loc[m, "recall"]:.3f} | {dev_avg.loc[m, "precision"]:.3f} | '
                     f'{dev_avg.loc[m, "ndcg"]:.3f} | {held_avg.loc[m, "recall"]:.3f} | '
                     f'{held_avg.loc[m, "precision"]:.3f} | {held_avg.loc[m, "ndcg"]:.3f} | '
                     f'{held_thick.loc[m, "ndcg"]:.3f} |')

    lines += [
        '',
        f'- Dev: {n_dev} queries, from `results_k5.csv`. Held-out: {n_held} scored queries, from `results_heldout_k5.csv`.',
        f'- Excluded from all held-out averages: {", ".join(f"\"{q}\"" for q in zero) or "none"} '
        f'({ZERO_NOTE.split(",")[0]}; all methods scored 0 by default). This means no relevant title was retrieved '
        'by any method, not that none exists in the database.',
        f'- The (>= {MIN_RELEVANT} relevant) column also excludes: {", ".join(f"\"{q}\"" for q in thin) or "none"} '
        f'({n_thick} queries left).',
        '- All held-out labels were made by Claude (`labeled_by = claude`); see `eval_labels_heldout.csv`.',
        '- Held-out queries were not used to choose RRF_K, and nothing was changed after these results were seen.',
    ]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == "__main__":

    parser = argparse.ArgumentParser(description='Score BM25, semantic and hybrid retrieval at k=5.')
    parser.add_argument('--set', choices=EVAL_SETS, default='dev',
                        help='which labels and queries to score (default: dev)')
    args = parser.parse_args()
    config = EVAL_SETS[args.set]

    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.max_colwidth', 60)

    print(f'Scoring the {args.set} set with RRF_K = {RRF_K}, labels from {config["labels"].name}')

    labels = load_labels(config['labels'])
    resources = load_resources(db_path)
    results = score_methods(resources, labels, k=5, queries=config['queries'])
    results, zero = add_zero_relevant_rows(results, config['queries'], labels)

    for query in zero:
        print(f'\nNOTE: "{query}": {ZERO_NOTE}')

    scored = results[results['in_average']]
    print('\nRecall@5 by query')
    print(scored.pivot(index='query', columns='method', values='recall')[METHODS].round(2))

    print('\nPrecision@5 by query')
    print(scored.pivot(index='query', columns='method', values='precision')[METHODS].round(2))

    print('\nNDCG@5 by query')
    print(scored.pivot(index='query', columns='method', values='ndcg')[METHODS].round(2))

    print('\nAverages')
    print(averages(results).round(3))

    table, counts = win_loss_tie(results)
    print('\nNDCG@5, hybrid vs bm25, per query')
    print(table.round(3).to_string())
    print(f"hybrid vs bm25: {counts['win']} wins, {counts['loss']} losses, {counts['tie']} ties")

    # queries with fewer than MIN_RELEVANT relevant titles move in large steps, so also show averages without them
    thin = sorted(scored.loc[scored['n_relevant'] < MIN_RELEVANT, 'query'].unique())
    print(f'\nAverages excluding queries with fewer than {MIN_RELEVANT} relevant titles')
    print('excluded:', thin or 'none')
    print(averages(results[~results['query'].isin(thin)]).round(3))

    results.to_csv(config['out'], index=False)
    print(f'\nSaved {config["out"].name}')

    if args.set == 'heldout':
        md_path = eval_dir / 'results_heldout.md'
        write_results_md(md_path, EVAL_SETS['dev']['out'], results, zero, thin)
        print(f'Saved {md_path.name}')

