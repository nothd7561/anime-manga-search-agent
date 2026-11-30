from dotenv import load_dotenv
import anthropic

from tools import SEARCH_TOOL

load_dotenv()
client = anthropic.Anthropic()

response = client.messages.create(
    model='claude-haiku-5-5',
    max_tokens=500,
    tools=[SEARCH_TOOL],
    messages=[{'role': 'user',
               'content': 'Recommend a short, finished Korean manhwa about revenge.'}],
)

print('stop_reason:', response.stop_reason)
for block in response.content:
    if block.type == 'tool_use':
        print('TOOL REQUEST:', block.name, block.input)
    else:
        print('TEXT:', block.text)