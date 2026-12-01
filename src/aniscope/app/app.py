import os

import streamlit as st
from dotenv import load_dotenv

from aniscope.retrieval.hybrid import load_resources, db_path, RRF_K
from aniscope.evaluation.build_pool import method_rankings
from aniscope.agent.tools import get_title_details
from aniscope.agent.grounding import check_grounding

load_dotenv()
#picks up ANTHROPIC_API_KEY from .env, the same way the agent does

MAX_AGENT_CALLS = 5
FOOTER = 'Unofficial, non-commercial educational project, not affiliated with AniList. Data from AniList.'
METHOD_LABELS = {'bm25': 'BM25 (keyword)', 'semantic': 'Semantic (embeddings)', 'hybrid': f'Hybrid (RRF, k={RRF_K})'}


@st.cache_resource(show_spinner='Loading database, BM25 index, embeddings and FAISS index...')
def get_resources():
    #loaded once per server process, shared by every session and rerun
    return load_resources(db_path)


def sidebar_filters():
    st.sidebar.header('Filters')
    st.sidebar.caption('These apply to the Search tab. The agent picks its own filters.')
    media_type = st.sidebar.selectbox('Type', ['any', 'ANIME', 'MANGA'])
    country = st.sidebar.selectbox('Country', ['any', 'JP', 'KR'])
    max_chapters_text = st.sidebar.text_input('Max chapters (blank = none)', '')

    filters = {'is_adult': 0}
    #adult titles are always excluded, the same as the agent's search tool
    if media_type != 'any':
        filters['type'] = media_type
    if country != 'any':
        filters['country'] = country

    max_chapters_text = max_chapters_text.strip()
    if max_chapters_text:
        if max_chapters_text.isdigit() and int(max_chapters_text) > 0:
            filters['max_chapters'] = int(max_chapters_text)
        else:
            st.sidebar.error('Max chapters must be a positive whole number. Ignoring it.')
    return filters


def show_result(rank, item):
    st.markdown(f"**{rank}. [{item['title']}]({item['url']})**")
    if item['english_title'] and item['english_title'] != item['title']:
        st.caption(item['english_title'])
    st.caption(f"{item['type']} · {item['country']} · {', '.join(item['genres']) or 'no genres'}")
    st.write(item['description'] or '_No description._')


def search_page(resources, filters):
    query = st.text_input('What are you looking for?', placeholder='an overpowered main character who hides his strength')
    if not query.strip():
        return

    rankings = method_rankings(query, filters, resources, n=5)
    #the same function the evaluation uses to rank each method, so hybrid uses the same RRF_K

    st.caption('The three columns are the three retrieval methods being compared, top 5 each.')
    columns = st.columns(3)
    for column, method in zip(columns, ['bm25', 'semantic', 'hybrid']):
        with column:
            st.subheader(METHOD_LABELS[method])
            details = get_title_details(db_path, rankings[method])
            if not details:
                st.info('No results match these filters.')
            for rank, item in enumerate(details, start=1):
                show_result(rank, item)


def agent_page(resources):
    from aniscope.agent.agent import answer
    #imported here because agent.py creates the Anthropic client at import time

    used = st.session_state.setdefault('agent_calls', 0)
    st.caption(f'Agent calls this session: {used} of {MAX_AGENT_CALLS}')

    if used >= MAX_AGENT_CALLS:
        st.warning(f'You have reached the limit of {MAX_AGENT_CALLS} agent calls for this session. '
                   'Reload in a new browser session to ask more, or use the Search tab.')
        return

    question = st.text_area('Ask for a recommendation', placeholder='Recommend a short, finished Korean manhwa about revenge.')
    if not st.button('Ask the agent'):
        return
    if not question.strip():
        st.error('Type a question first.')
        return

    st.session_state['agent_calls'] += 1
    #counted before the call so a failed call still uses up one of the 5

    try:
        with st.spinner('The agent is searching...'):
            record = answer(question, resources)
    except Exception as error:
        st.error(f'The agent call failed: {error}')
        return

    st.subheader('Answer')
    st.markdown(record['answer'])

    st.subheader('Searches it ran')
    if not record['tool_calls']:
        st.write('None.')
    for number, call in enumerate(record['tool_calls'], start=1):
        with st.expander(f"Search {number}: {call['input']}"):
            for item in call['results']:
                st.markdown(f"- [{item['title']}]({item['url']}) ({item['type']}, {item['country']})")

    st.subheader('Grounding check')
    check = check_grounding(record)
    st.write(f"{check['searched']} searches, {check['links']} AniList links in the answer.")
    if check['ungrounded']:
        st.error(f"Ungrounded: the answer links to ids the search never returned: {check['ungrounded']}")
    elif check['links']:
        st.success('Every linked title was returned by the search.')
    else:
        st.info('The answer links no titles.')


def main():
    st.set_page_config(page_title='AniScope', layout='wide')
    st.title('AniScope')

    resources = get_resources()
    filters = sidebar_filters()

    if os.environ.get('ANTHROPIC_API_KEY'):
        search_tab, agent_tab = st.tabs(['Search', 'Agent'])
        with search_tab:
            search_page(resources, filters)
        with agent_tab:
            agent_page(resources)
    else:
        search_page(resources, filters)

    st.divider()
    st.caption(FOOTER)


main()
