import csv
import sqlite3
from pathlib import Path

file_dir = Path(__file__).resolve().parents[3]
db_path = file_dir / 'data' / 'processed' / 'aniscope.db'
src = file_dir / 'data' / 'processed' / 'eval_labels.csv'   # whichever file holds your labels
out = file_dir / 'data' / 'processed' / 'eval_to_label.csv'

with open(src, newline='', encoding='utf-8-sig') as f:
    rows = [r for r in csv.DictReader(f) if r['relevant'].strip() == '']

conn = sqlite3.connect(db_path)
with open(out, 'w', newline='', encoding='utf-8-sig') as f:
    writer = csv.writer(f)
    writer.writerow(['query', 'id', 'title', 'type', 'country', 'description'])
    for r in rows:
        found = conn.execute(
            'SELECT type, country, substr(description_clean, 1, 400) FROM media WHERE id = ?',
            (int(r['id']),)).fetchone()
        writer.writerow([r['query'], r['id'], r['title'], *found])
conn.close()
print(len(rows), 'rows exported')