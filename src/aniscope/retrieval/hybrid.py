import sqlite3
from pathlib import Path

file_dir = Path(__file__).resolve().parents[3]

db_path = file_dir / 'data' / 'processed' / 'aniscope.db'

def rrf(rankings_bm25: list, rankings_semantic: list, k: int):
    #takes a list of ranked id lists and returns ids sorted by fused score
    
    scores = {}
    for rank, title_id in enumerate(rankings_bm25, start=1):
        scores[title_id] = scores.get(title_id, 0) + 1 / (k + rank)
            

    for rank, title_id in enumerate(rankings_semantic, start=1):
        scores[title_id] = scores.get(title_id, 0) + 1 / (k + rank)

    scores = sorted(scores, key=scores.get, reverse=True)

    return scores


ALLOWED_COLUMNS = {'country', 'type', 'format', 'status'}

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

    for id in ids:
        if titles[id] not in title_set:
            title_set.add(titles[id].lower())

    return title_set

def hybrid_search(query: str, filters, k: int)

if __name__ == "__main__":
    print(rrf([101, 205, 330], [205, 330, 101], 60))
    print(len(allowed_ids(db_path, None)))                                     # all titles
    print(len(allowed_ids(db_path, {'country': 'KR'})))
    print(len(allowed_ids(db_path, {'type': 'ANIME'})))
    print(len(allowed_ids(db_path, {'country': 'KR', 'max_chapters': 60})))

    
        