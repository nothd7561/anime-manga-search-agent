"""Build the judging pool for the 12 held-out queries.

The 13 queries in build_pool.EVAL_QUERIES were used to choose RRF_K, so they are
the development set. These 12 were cut from the original 25 before any tuning,
so they were never pooled, labeled or used to choose RRF_K.

This script reuses the dev pool logic (top 10 per method, same filters, same
duplicate collapsing) and writes a CSV for blind labeling. It makes no API calls
and does not touch the dev queries or their labels.

Run:  python src/aniscope/evaluation/build_pool_heldout.py
"""

import csv
import random
import sqlite3
from pathlib import Path

from aniscope.evaluation.build_pool import EVAL_QUERIES, method_rankings, build_pool
from aniscope.retrieval.hybrid import load_resources, db_path, RRF_K

file_dir = Path(__file__).resolve().parents[3]
out_path = file_dir / 'data' / 'processed' / 'eval_to_label_heldout.csv'

SEED = 42           # fixed seed so the shuffle is the same every run
POOL_DEPTH = 10     # top 10 per method, same as the dev pool
DESC_CHARS = 300

HELDOUT_QUERIES = [
    ('Hunter x Hunter', None),
    ('Fullmetal Alchemist', None),
    ('a girl who disguises herself as a boy', None),
    ('players trapped inside a deadly video game', None),
    ('wholesome romance between coworkers', None),
    ('sports underdog team', None),
    ('heartbreaking tearjerker', None),
    ('school mystery with supernatural elements', None),
    ('space opera with political intrigue', None),
    ('magic academy with a cheat protagonist', None),
    ('psychological horror', {'type': 'ANIME', 'status': 'FINISHED'}),
    ('time travel', {'type': 'MANGA', 'country': 'JP', 'max_chapters': 30}),
]


def check_no_dev_overlap(heldout, dev):
    #stop if any held-out query is also a dev query, so the two sets stay separate
    overlap = {q for q, _ in heldout} & {q for q, _ in dev}
    if overlap:
        raise ValueError(f'Held-out queries overlap the dev set: {sorted(overlap)}')


def pool_for_query(query, filters, resources):
    #get each method's top 10, merge them into one pool, and count the titles all three agree on
    rankings = method_rankings(query, filters, resources, n=POOL_DEPTH)
    pool = build_pool(rankings)
    agreed = set(rankings['bm25']) & set(rankings['semantic']) & set(rankings['hybrid'])
    return pool, len(agreed)


def load_title_info(db_path, ids):
    #look up the english title, genres and a short description for each id in the pool
    placeholders = ','.join('?' * len(ids))
    conn = sqlite3.connect(db_path)
    try:
        media = conn.execute(
            f'SELECT id, title_english, description_clean FROM media WHERE id IN ({placeholders})',
            ids).fetchall()
        genre_rows = conn.execute(
            f'SELECT media_id, genre FROM genres WHERE media_id IN ({placeholders})',
            ids).fetchall()
    finally:
        conn.close()

    genres = {}
    for media_id, genre in genre_rows:
        genres.setdefault(media_id, []).append(genre)

    info = {}
    for media_id, english, description in media:
        info[media_id] = {
            'english_title': english or '',
            'genres': ', '.join(sorted(genres.get(media_id, []))),
            'description': (description or '')[:DESC_CHARS],
        }
    return info


def write_heldout_csv(queries, resources, path):
    #build every held-out pool, shuffle the rows within each query, and write the labeling sheet
    if path.exists():
        #never overwrite: the file may already contain labels
        raise FileExistsError(f'{path} already exists. Move or rename it before rebuilding.')

    titles = resources['titles']
    rng = random.Random(SEED)
    summary = []

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['query', 'id', 'title', 'english_title', 'genres', 'description',
                         'relevant', 'labeled_by', 'confidence'])

        for query, filters in queries:
            pool, agreed = pool_for_query(query, filters, resources)
            info = load_title_info(db_path, pool)

            rng.shuffle(pool)
            #shuffling hides which method found each title (the pool lists bm25 hits first otherwise)

            for title_id in pool:
                row = info[title_id]
                writer.writerow([query, title_id, titles[title_id], row['english_title'],
                                 row['genres'], row['description'], '', '', ''])
            summary.append((query, len(pool), agreed))

    return summary


if __name__ == "__main__":
    check_no_dev_overlap(HELDOUT_QUERIES, EVAL_QUERIES)
    print(f'RRF_K = {RRF_K} (unchanged)')

    resources = load_resources(db_path)
    summary = write_heldout_csv(HELDOUT_QUERIES, resources, out_path)

    print(f'\n{"query":55} {"pool":>5} {"all 3 agree":>12}')
    for query, size, agreed in summary:
        print(f'{query:55} {size:5} {agreed:12}')
    print(f'\n{sum(s for _, s, _ in summary)} rows written to {out_path}')
