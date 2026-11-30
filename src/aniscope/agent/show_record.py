import json
import sys
from pathlib import Path

log_path = Path(__file__).resolve().parent / 'logs' / 'conversations.jsonl'

with open(log_path, encoding='utf-8') as f:
    records = [json.loads(line) for line in f if line.strip()]
    #skip blank lines so a stray empty line doesn't crash json.loads

if len(sys.argv) < 2:
    #no question number given: list them all instead of crashing
    for i, record in enumerate(records):
        print(i, record['question'])
    print('\nUsage: python show_record.py <number>')
    sys.exit()

n = int(sys.argv[1])    # question number, counting from 0

record = records[n]
print('Q:', record['question'], '\n')
for call in record['tool_calls']:
    print('SEARCH INPUT:', call['input'])
    for result in call['results']:
        print(json.dumps(result, indent=2, ensure_ascii=False))
print('\nANSWER:\n', record['answer'])
