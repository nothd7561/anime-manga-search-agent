import math
import pandas as pd
from pathlib import Path

from build_pool import EVAL_QUERIES, method_rankings, load_resources, db_path

labels_path = Path(__file__).resolve().parent / 'eval_labels_full.csv'
csv_path = Path(__file__).resolve().parent / 'eval_labels_full.csv'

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

def score_methods(resources, labels, k=5):
    rows = []
    for query, filters in EVAL_QUERIES:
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


if __name__ == "__main__":
    
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.max_colwidth', 60)

    labels = load_labels(labels_path)
    resources = load_resources(db_path)
    results = score_methods(resources, labels, k=5)

    print('\nRecall@5 by query')
    print(results.pivot(index='query', columns='method', values='recall').round(2))

    print('\nPrecision@5 by query')
    print(results.pivot(index='query', columns='method', values='precision').round(2))

    print('\nNDCG@5 by query')
    print(results.pivot(index='query', columns='method', values='ndcg').round(2))

    print('\nAverages')
    print(results.groupby('method')[['recall', 'precision', 'ndcg']].mean().round(3))

    results.to_csv(Path(__file__).resolve().parent / 'results_k5.csv', index=False)

