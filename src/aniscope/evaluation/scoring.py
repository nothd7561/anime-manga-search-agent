import pandas as pd
from pathlib import Path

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


if __name__ == "__main__":
    ranked = [1, 2, 3, 4, 5]
    relevant = {2, 4, 9, 10, 11, 12}
    print(recall_at_k(ranked, relevant, 5), precision_at_k(ranked,relevant,5))

            
            


