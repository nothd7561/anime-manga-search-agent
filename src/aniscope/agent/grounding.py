import json
import re
from pathlib import Path

LINK_ID = re.compile(r'https://anilist\.co/(?:anime|manga)/(\d+)')
log_path = Path(__file__).resolve().parent / 'logs' / 'conversations.jsonl'


def check_grounding(record):
    # ids of every title the answer links to
    answer_ids = {int(x) for x in LINK_ID.findall(record['answer'])}

    # ids of every title the search tool actually returned in this conversation
    result_ids = set()
    for call in record['tool_calls']:
        for result in call['results']:
            result_ids.add(result['id'])

    ungrounded = answer_ids - result_ids   # linked in the answer but never retrieved
    return {
        'searched': len(record['tool_calls']),
        'links': len(answer_ids),
        'ungrounded': sorted(ungrounded),
    }


if __name__ == "__main__":
    records = []
    with open(log_path, encoding='utf-8') as f:
        for line in f:
            records.append(json.loads(line))

    total_links = 0
    total_ungrounded = 0

    for record in records:
        check = check_grounding(record)
        total_links += check['links']
        total_ungrounded += len(check['ungrounded'])

        flag = ''
        if check['ungrounded']:
            flag = '  <-- UNGROUNDED'
        elif check['searched'] > 0 and check['links'] == 0:
            flag = '  <-- searched but no links'

        print(f"{check['searched']} searches | {check['links']} links | {record['question'][:60]}{flag}")
        if check['ungrounded']:
            print('    ungrounded ids:', check['ungrounded'])

    print(f'\n{total_links - total_ungrounded} of {total_links} links grounded across {len(records)} answers')