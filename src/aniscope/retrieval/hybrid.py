import sqlite3
from pathlib import Path
from aniscope.retrieval.keyword_search import build_index, search
from aniscope.retrieval.semantic_search import search_semantic, load_or_build_embeddings, build_faiss_index
from aniscope.retrieval.documents import load_documents, media_query, genre_query, tags_query
from sentence_transformers import SentenceTransformer
import pandas as pd


file_dir = Path(__file__).resolve().parents[3]

db_path = file_dir / 'data' / 'processed' / 'aniscope.db'

emb_path = file_dir / 'data' / 'processed' / 'embeddings.npy'
ids_path = file_dir / 'data' / 'processed' / 'embedding_ids.json'

RRF_K = 20
CANDIDATES = 200


def rrf(rankings_bm25: list, rankings_semantic: list, k: int):
    #takes a list of ranked id lists and returns ids sorted by fused score
    
    scores = {}
    for rank, title_id in enumerate(rankings_bm25, start=1):
        scores[title_id] = scores.get(title_id, 0) + 1 / (k + rank)
            

    for rank, title_id in enumerate(rankings_semantic, start=1):
        scores[title_id] = scores.get(title_id, 0) + 1 / (k + rank)

    scores = sorted(scores, key=scores.get, reverse=True)

    return scores


ALLOWED_COLUMNS = {'country', 'type', 'format', 'status', 'is_adult'}

def allowed_ids(db_path, filters):
    #It asks the database a yes/no question, "which titles meet these requirements?", and returns the ids of every title that does
    #pass the requirements for the search and return only whats wanted
    
    conditions = []
    values = []

    if filters:
        for column, value in filters.items():
            if column == 'max_chapters':
                conditions.append('chapters < ?')
                conditions.append('length_known = 1')
                values.append(value)
            elif column in ALLOWED_COLUMNS:
                conditions.append(f'{column} = ?')
                values.append(value)
            else:
                raise ValueError(f'Unknown filter: {column}')

    sql = 'SELECT id FROM media'
    if conditions:
        sql += ' WHERE ' + ' AND '.join(conditions)

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(sql, values).fetchall()
    finally:
        conn.close()

    return {row[0] for row in rows}

def collapse_duplicates(ids: list, titles: dict):
    #get rid of repeating titles in the returned result
    title_set = set()
    id_list = []

    for title_id in ids:
        title = titles[title_id].lower()
        if title not in title_set:
            title_set.add(title)
            id_list.append(title_id)


    return id_list

def load_resources(db_path):
    documents, titles = load_documents(db_path, media_query, genre_query, tags_query)
    bm25_ids, bm25_index = build_index(documents)
    model = SentenceTransformer('all-MiniLM-L6-v2')
    semantic_ids, embeddings = load_or_build_embeddings(emb_path, ids_path, documents)
    faiss_index = build_faiss_index(embeddings)

    resources = {
    'titles': titles,
    'bm25_index': bm25_index,
    'bm25_ids': bm25_ids,
    'model': model,
    'faiss_index': faiss_index,
    'semantic_ids': semantic_ids}

    return resources

def hybrid_search(query: str, filters, resources, k: int):
    titles = resources['titles']

    bm25_results = search(resources['bm25_index'], resources['bm25_ids'], titles, query, CANDIDATES)
    bm25_ids = [r[0] for r in bm25_results]

    semantic_results = search_semantic(resources['faiss_index'],
                                resources['model'],
                                resources['semantic_ids'],
                                titles, query, CANDIDATES)
    semantic_ids = [r[0] for r in semantic_results]

    if filters:
        allowed = allowed_ids(db_path, filters)
        bm25_ids = [i for i in bm25_ids if i in allowed]
        # same for the semantic list
        semantic_ids = [i for i in semantic_ids if i in allowed]

    fused_ids = rrf(bm25_ids, semantic_ids, RRF_K)
    id_list = collapse_duplicates(fused_ids, titles)

    results = []
    for title_id in id_list[:k]:
        results.append((title_id, titles[title_id]))
    return results

def top_names(results, titles, k=5):
    """Collapse duplicate titles, then keep the first k names."""
    ids = collapse_duplicates([r[0] for r in results], titles)
    return [titles[i] for i in ids[:k]]


if __name__ == "__main__":
    resources = load_resources(db_path)
    titles = resources['titles']

    queries = [
        'revenge dark fantasy',
        'time loop romance',
        'cooking competition',
        'reincarnated villain',
        'slow burn mystery',
        'vengeance',
        'reborn as the antagonist',
    ]

    for query in queries:
        # Ask for 200, then collapse, then cut to 5, so duplicates can't eat slots.
        bm25 = search(resources['bm25_index'], resources['bm25_ids'], titles, query, CANDIDATES)
        semantic = search_semantic(resources['faiss_index'], resources['model'],
                                   resources['semantic_ids'], titles, query, CANDIDATES)
        hybrid = hybrid_search(query, None, resources, 5)

        print(f'\n=== {query} ===')
        print('BM25:    ', top_names(bm25, titles))
        print('Semantic:', top_names(semantic, titles))
        print('Hybrid:  ', [name for title_id, name in hybrid])


    verdicts = {
        'revenge dark fantasy':     {'bm25': 3, 'semantic': 4, 'hybrid': 4},
        'time loop romance':        {'bm25': 2, 'semantic': 1, 'hybrid': 3},
        'cooking competition':      {'bm25': 2, 'semantic': 2, 'hybrid': 2},
        'reincarnated villain':     {'bm25': 3, 'semantic': 2, 'hybrid': 3},
        'slow burn mystery':        {'bm25': 1, 'semantic': 1, 'hybrid': 1},
        'vengeance':                {'bm25': 4, 'semantic': 4, 'hybrid': 5},
        'reborn as the antagonist': {'bm25': 2, 'semantic': 4, 'hybrid': 1},
    }

    for method in ['bm25', 'semantic', 'hybrid']:
        total = sum(v[method] for v in verdicts.values())
        print(f'{method}: {total}/35  ({total / 35:.0%})')

    df = pd.DataFrame.from_dict(verdicts, orient="index")
    df.index.name = "Query"

    print(df.to_string())
