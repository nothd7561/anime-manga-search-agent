from scoring import load_labels, labels_path
from build_pool import load_resources, db_path, search, search_semantic

query = 'a man starts over after being betrayed by his party'

if __name__ == "__main__":
    labels = load_labels(labels_path)
    resources = load_resources(db_path)
    titles = resources['titles']

    bm25 = search(resources['bm25_index'], resources['bm25_ids'], titles, query, 200)
    sem = search_semantic(resources['faiss_index'], resources['model'],
                          resources['semantic_ids'], titles, query, 200)

    bm25_rank = {r[0]: i for i, r in enumerate(bm25, start=1)}
    sem_rank = {r[0]: i for i, r in enumerate(sem, start=1)}

    print('BM25 rank | semantic rank | title')
    for title_id in labels[query]:
        print(bm25_rank.get(title_id), '|', sem_rank.get(title_id), '|', titles[title_id][:50])