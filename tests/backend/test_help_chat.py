"""@CinemaBot asked how something works: which topics of the Help guide it's given to answer from, and when it's given none, because
they're talking about a film. The questions are in fixtures/help_questions.json, and the site's search is held to the same ones
(frontend/tests/help.test.jsx). What the bot does with them: tests/bot/test_bot_how_to.py."""
import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import help_ai
import help_chat
from helpers import H, client

QUESTIONS = json.loads((Path(__file__).parents[1] / 'fixtures' / 'help_questions.json').read_text())


def test_what_people_ask_finds_its_topic():
    wrong = [(q, want, help_chat.asks(q)) for q, want in QUESTIONS['asked'].items() if not set(help_chat.asks(q)) & set(want.split())]
    assert not wrong, '\n'.join(map(str, wrong))
    assert len(QUESTIONS['asked']) > 170
    assert not [q for q in QUESTIONS['asked'] if help_chat.asks(q, 'polls') != help_chat.asks(q)]      # one that names its thing isn't about what was just posted


def test_talk_about_films_is_left_to_the_chatbot():
    taken = [(q, help_chat.asks(q)) for q in QUESTIONS['films'] if help_chat.asks(q)]
    assert not taken, '\n'.join(map(str, taken))
    assert len(QUESTIONS['films']) > 120


@pytest.mark.parametrize('on', [None, 'trivia', 'bingo', 'polls'])
def test_so_is_everything_else_people_say(on):
    """Jokes, insults, small talk and questions about the bot itself: whatever it said last, none of it is asking how something works."""
    taken = [(q, help_chat.asks(q, on)) for q in QUESTIONS['talk'] + QUESTIONS['films'] if help_chat.asks(q, on)]
    assert not taken, '\n'.join(map(str, taken))
    assert len(QUESTIONS['talk']) > 180


# Asked with nothing in it that says it's ours.
NOT_BY_ITS_TITLE = {'where-to-start', 'film-theatre-pages', 'check-in', 'stars-next-to', 'taste-where', 'favorites-booked', 'still-title', 'who-to-challenge', 'diary-theatre'}


def test_a_topic_is_found_by_its_own_question():
    """A new one too: if it isn't, put what people call it in its `also`, or in help_chat.OURS."""
    lost = {tid for tid, t in help_ai.guide()['topics'].items() if tid not in help_chat.asks(t['q'])}
    assert lost <= NOT_BY_ITS_TITLE, lost - NOT_BY_ITS_TITLE


def test_every_topic_it_names_is_in_the_guide():
    topics = help_ai.guide()['topics']
    assert {t for want in QUESTIONS['asked'].values() for t in want.split()} <= set(topics)
    assert set(help_chat.SWITCH) | {t for _, t in help_chat.ASKED_STRAIGHT} <= set(topics)


def test_its_given_the_topic_whole_and_the_next_in_short():
    how = help_chat.about('how does bingo work?')
    first, *rest = how['topics']
    whole = help_ai.guide()['topics']['bingo']
    assert first == {'id': 'bingo', 'q': whole['q'], 'a': help_ai.plain(whole['a'])} and '](' not in first['a']
    assert how['said'] == whole['says'] and how['off'] is None
    assert rest and all(len(t['a']) <= 450 for t in rest)
    both = help_chat.about('does letterboxd count for bingo')['topics']                 # about two things: both whole
    assert {'letterboxd-connect', 'bingo'} <= {t['id'] for t in both if t['a'] == help_ai.plain(help_ai.guide()['topics'][t['id']]['a'])}
    assert help_chat.about('how does inception work') is None


def test_what_goes_with_the_question_before():
    of = lambda text, before, on=None: (help_chat.about(text, on=on, before=before) or {'topics': [{'id': None}]})['topics'][0]['id']
    assert of('what about at home', 'how does bingo work') == 'bingo' and of('what about at home', 'is heat good') is None
    assert of('and what do kernels do', 'how does bingo work') == 'earn-kernels'                    # it says which itself
    assert of('and at home', 'how does this work', 'closest') == 'closest'


def test_a_game_the_club_has_off():
    on = NS(bingo_enabled=True)
    assert help_chat.about('how does bingo work', NS(bingo_enabled=False))['off'] == 'Bingo' and help_chat.about('how does bingo work', on)['off'] is None
    assert help_chat.about('how do i get kernels', on)['off'] is None                   # no switch of its own


@pytest.mark.parametrize('text, on, topic', [
    ('how does this work?', 'bingo', 'bingo'), ('what is this', 'closest', 'closest'), ('and what do i win', 'bingo', 'bingo'), ('how do i get one?', 'earn-kernels', 'earn-kernels'),
    ('how does trivia work', 'bingo', 'trivia'), ('how does this work?', None, 'bot'), ('how does this work?', 'not-a-topic', 'bot')])
def test_this_is_what_it_last_posted(text, on, topic):
    assert help_chat.asks(text, on)[0] == topic


@pytest.mark.parametrize('text', ['what is that movie about', 'did you like it', 'who directed it', 'is it good', 'what do you think of that', 'lol nice', 'answer my question', 'why are you like this', 'what do i do now'])
def test_but_not_when_its_only_talk(text):
    assert help_chat.asks(text, 'bingo') == []


def test_a_short_answer_is_short_and_fits_the_long_one():
    """`says` in help.json: what the bot goes by. Any number of kernels in it is in the topic too."""
    for tid, t in help_ai.guide()['topics'].items():
        if not t.get('says'):
            continue
        assert len(t['says']) <= 450 and '](' not in t['says'] and '—' not in t['says'], tid
        words = dict(zip('zero one two three four five six seven eight nine ten'.split(), map(str, range(11))))
        there = set(re.findall(r'\d+', t['a'])) | {words[w.lower()] for w in re.findall(r'[A-Za-z]+', t['a']) if w.lower() in words}
        there |= {'5', '2'} if tid == 'check-in' else set()                          # (its topic sends them to earn-kernels for how many)
        assert set(re.findall(r'\d+', t['says'])) <= there, (tid, set(re.findall(r'\d+', t['says'])) - there)


# ─── The routes ───────────────────────────────────────────────────────────────

def test_the_chatbots_context_is_only_the_guide():
    """Nothing about whoever's asking goes with it."""
    import full_club
    i = full_club.build()
    who = {'discord_user_id': str(i.d['Wilhelmina']), 'group_id': 1}
    ctx = client().get('/api/internal/chat-context', headers=H, query_string={**who, 'prompt': 'how does bingo work'}).json
    assert set(ctx) == {'user', 'seen', 'unsaid', 'help', 'club'} and ctx['user'] == {'linked': True} and ctx['help']['topics'][0]['id'] == 'bingo'
    film = client().get('/api/internal/chat-context', headers=H, query_string={**who, 'prompt': 'how does inception work'}).json
    assert 'help' not in film and film['user']['name']
    assert client().get('/api/internal/chat-context', headers=H, query_string={**who, 'prompt': 'how does bingo work', 'talk': '1'}).json.get('help') is None
    assert client().get('/api/internal/chat-context', headers=H, query_string={**who, 'prompt': 'how does this work', 'on': 'polls'}).json['help']['topics'][0]['id'] == 'polls'


def test_anybody_may_ask_the_guide():
    ask = lambda **q: client().get('/api/internal/how-it-works', headers=H, query_string=q).json
    assert ask(prompt='how do i get kernels')['topics'][0]['id'] == 'earn-kernels' and ask(prompt='best film of 1999?') == {} and ask() == {}
    assert client().get('/api/internal/how-it-works', query_string={'prompt': 'how do i get kernels'}).status_code in (401, 403)
