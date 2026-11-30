import json
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from aniscope.agent.tools import SEARCH_TOOL, run_search_titles, load_resources, db_path

load_dotenv()
client = anthropic.Anthropic()

MODEL = 'claude-haiku-5-5'
MAX_TURNS = 5

SYSTEM_PROMPT = """You are AniScope, an assistant that recommends anime, manga and manhwa.

Rules:
- You only cover anime, manga and manhwa. For anything else, say so.
- Use the search_titles tool for any request to find, recommend or compare titles.
- Only recommend titles that appear in the tool results. Never name a title from your own
  knowledge, and never state facts about a title (plot, chapter count, score) that are not in the results.
- If the results do not fit the request, say so plainly. You may search again with a different query.
- Recommend at most 3 titles. For each, give the title, one sentence on why it fits, drawn
  from its description, and its AniList link.
- Describe a title only with what its description or genres say. If you infer anything beyond
  that (tone, pacing, how it ends), mark it with "seems", or leave it out.
- Mention chapters or episodes when the user asked about length, using the numbers in the results.
- If the question is about anime, manga or manhwa but is not a request for titles, answer briefly without searching.

Filters:
- Only set type, country or max_chapters when the user clearly asks for it.
- Medium words map to filters exactly like this:
  - "anime" means type: ANIME
  - "manga" means type: MANGA
  - "manhwa" means country: KR and type: MANGA
- Manhua (Chinese comics) is not in the database. If the user asks for manhua, say so plainly
  and do not search for it.
- A retry search must never add a medium filter the user did not name. "Like Death Note" does not
  say anime or manga, so neither the first search nor any retry sets type or country.
- If the user asks for something "short", use max_chapters 60. "Very short" means 30."""


def answer(question, resources):
    messages = [{'role': 'user', 'content': question}]
    tool_calls = []
    #keeps every search Claude ran and what it got back, so the conversation can be logged

    for _ in range(MAX_TURNS):
        response = client.messages.create(
            model=MODEL,
            max_tokens=1000,
            system=SYSTEM_PROMPT,
            tools=[SEARCH_TOOL],
            messages=messages,
        )

        if response.stop_reason != 'tool_use':
            final_text = ''.join(b.text for b in response.content if b.type == 'text')
            return {'question': question, 'answer': final_text, 'tool_calls': tool_calls}

        messages.append({'role': 'assistant', 'content': response.content})

        tool_results = []
        for block in response.content:
            if block.type != 'tool_use':
                continue
            print('[tool call]', block.name, block.input)
            try:
                if block.name != 'search_titles':
                    raise ValueError(f'Unknown tool: {block.name}')
                details = run_search_titles(block.input, resources)
                tool_calls.append({'input': block.input, 'results': details})
                tool_results.append({
                    'type': 'tool_result',
                    'tool_use_id': block.id,
                    'content': json.dumps(details, ensure_ascii=False),
                })
            except Exception as error:
                tool_results.append({
                    'type': 'tool_result',
                    'tool_use_id': block.id,
                    'content': f'Tool failed: {error}',
                    'is_error': True,
                })

        messages.append({'role': 'user', 'content': tool_results})

    return {'question': question, 'answer': 'Sorry, I could not finish that search.',
            'tool_calls': tool_calls}


TEST_QUESTIONS = [
    'Recommend a short, finished Korean manhwa about revenge.',
    'I loved Death Note. What else is like it?',
    "What's a manhwa?",
    'A cooking manhwa under 10 chapters.',
    'A cozy anime about food.',
    'Something like Attack on Titan but shorter.',
    'A romance with a villainess, finished, under 60 chapters.',
    'Dark fantasy manga with a revenge plot.',
    'An overpowered protagonist who hides his strength, as an anime.',
    'A psychological thriller with mind games.',
    'A heartwarming found family story.',
    'A post-apocalyptic survival manhwa.',
    'Recommend a sports anime about an underdog team.',
    'A mystery that is a slow burn.',
    'A Japanese manga under 20 chapters that is completed.',
    'Something to watch tonight, I am in the mood for something sad.',
    'A space opera with political intrigue.',
    'A manhwa where the main character starts over after a betrayal.',
    'Who won the 2024 World Series?',
    'Recommend a zxqv blorptastic title.',
    'Recommend a good manhua.',
]


if __name__ == "__main__":
    log_path = Path(__file__).resolve().parent / 'logs' / 'conversations.jsonl'
    log_path.parent.mkdir(exist_ok=True)

    resources = load_resources(db_path)
    for question in TEST_QUESTIONS:
        record = answer(question, resources)
        print('\nQ:', question)
        print(record['answer'])
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')