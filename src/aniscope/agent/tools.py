import sqlite3
from pathlib import Path

from aniscope.retrieval.hybrid import hybrid_search, load_resources

file_dir = Path(__file__).resolve().parents[3]

db_path = file_dir / 'data' / 'processed' / 'aniscope.db'

SEARCH_TOOL = {
    'name': 'search_titles',
    'description': (
        'Search a database of about 7,000 anime, manga and manhwa titles from AniList. '
        'Returns the best matches with descriptions. Use it for any request to find, '
        'recommend or compare titles. Only set a filter when the user states a clear '
        'requirement for it.'
    ),
    'input_schema': {
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': 'What the user is looking for, in natural language.',
            },
            'type': {
                'type': 'string',
                'enum': ['ANIME', 'MANGA'],
                'description': 'ANIME for anime. MANGA covers both manga and manhwa.',
            },
            'country': {
                'type': 'string',
                'description': 'Country of origin code. JP is Japanese, KR is Korean (manhwa).',
            },
            'max_chapters': {
                'type': 'integer',
                'description': 'Only titles that are finished and have fewer than this many chapters.',
            },
        },
        'required': ['query'],
    },
}

SUPPORTED_FILTERS = {'type', 'country', 'max_chapters'}

def arguments_to_filters(arguments: dict):
    filters = {}

    for key in SUPPORTED_FILTERS: #loop through our valid filters
        if arguments.get(key) is not None: #if the key value is not empty add the pair to filters dict
            filters[key] = arguments[key]
    return filters

def get_title_details(db_path: Path, ids: list):
    if not ids:
        return []

    placeholders = ','.join('?' * len(ids))

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        media_rows = conn.execute(
            f'''SELECT id, title_romaji, title_english, type, country, format, status,
                       episodes, chapters, average_score, site_url,
                       description_clean
                FROM media
                WHERE id IN ({placeholders})''', ids).fetchall()
        genre_rows = conn.execute(
            f'SELECT media_id, genre FROM genres WHERE media_id IN ({placeholders})',
            ids).fetchall()
    finally:
        conn.close()

    genres = {}
    for row in genre_rows:
        genres.setdefault(row['media_id'], []).append(row['genre'])

    by_id = {}
    for row in media_rows:
        description = row['description_clean'] or ''
        by_id[row['id']] = {
            'id': row['id'],
            'title': row['title_romaji'],
            'english_title': row['title_english'],
            'type': row['type'],
            'country': row['country'],
            'format': row['format'],
            'status': row['status'],
            'episodes': row['episodes'],
            'chapters': row['chapters'],
            'score': row['average_score'],
            'genres': genres.get(row['id'], []),
            'description': description[:300],
            'url': row['site_url'],
        }

    return [by_id[i] for i in ids if i in by_id]

def run_search_titles(order: dict, resources, k: int = 5):
    #takes claudes order and returns the plate

    query = order['query']
    filters = arguments_to_filters(order)
    filters['is_adult'] = 0
    #always exclude adult titles in code, so the model never sees them
    results = hybrid_search(query, filters, resources, k)
    ids = [title_id for title_id, name in results]

    return get_title_details(db_path, ids)

if __name__ == "__main__":
    resources = load_resources(db_path)
    order = {'query': 'revenge manhwa', 'type': 'MANGA', 'country': 'KR', 'max_chapters': 60}
    for d in run_search_titles(order, resources):
        print(d['title'], '|', d['country'], d['type'], d['status'], d['chapters'])