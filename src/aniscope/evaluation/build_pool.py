import csv
from pathlib import Path

file_dir = Path(__file__).resolve().parents[3]

from aniscope.retrieval.hybrid import (
    load_resources,
    hybrid_search,
    allowed_ids,
    collapse_duplicates,
    db_path,
)
from aniscope.retrieval.keyword_search import search
from aniscope.retrieval.semantic_search import search_semantic

EVAL_QUERIES = [
    ('Attack on Titan', None),
    ('Death Note', None),
    ('a genius student who manipulates others from the shadows', None),
    ('an ordinary person summoned to another world as a hero', None),
    ('an overpowered main character who hides his strength', None),
    ('a man starts over after being betrayed by his party', None),
    ('cozy slice of life about food', None),
    ('psychological thriller with mind games', None),
    ('bleak post-apocalyptic survival', None),
    ('enemies to lovers', None),
    ('found family', None),
    ('revenge story', {'country': 'KR', 'type': 'MANGA'}),
    ('romance fantasy with a villainess', {'country': 'KR', 'type': 'MANGA', 'max_chapters': 60}),
]


def method_rankings(query, filters, resources, n=10):
    """Top-n ids from each method, filtered and with duplicate titles collapsed."""
    titles = resources['titles']
    allowed = allowed_ids(db_path, filters) if filters else None

    bm25 = search(resources['bm25_index'], resources['bm25_ids'], titles, query, 200)
    semantic = search_semantic(resources['faiss_index'], resources['model'],
                               resources['semantic_ids'], titles, query, 200)
    hybrid = hybrid_search(query, filters, resources, n)

    rankings = {}
    for name, results in [('bm25', bm25), ('semantic', semantic)]:
        ids = [r[0] for r in results]
        if allowed is not None:
            ids = [i for i in ids if i in allowed]
        rankings[name] = collapse_duplicates(ids, titles)[:n]
    rankings['hybrid'] = [title_id for title_id, name in hybrid]
    return rankings


def build_pool(rankings):
    """Merge all methods' ids into one list with no repeats."""
    pool = []
    for ids in rankings.values():
        for title_id in ids:
            if title_id not in pool:
                pool.append(title_id)
    return pool


def write_pool_csv(queries, resources, path, n=10):
    titles = resources['titles']
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['query', 'id', 'title', 'relevant'])
        for query, filters in queries:
            pool = build_pool(method_rankings(query, filters, resources, n))
            for title_id in pool:
                writer.writerow([query, title_id, titles[title_id], ''])
            print(f'{query}: {len(pool)} titles')


if __name__ == "__main__":
    resources = load_resources(db_path)
    out_path = file_dir / 'data' / 'processed' / 'eval_pool.csv'
    write_pool_csv(EVAL_QUERIES, resources, out_path)