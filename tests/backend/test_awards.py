"""Ready-made awards ballots (awards.py): "Oscars 2027" becomes that year's real
categories and nominees, looked up once and checked against the pages; before
they're out, it says so."""
import json
from datetime import datetime

import pytest

import test_poll_drafts as drafts
from helpers import H, client

club = drafts.club                             # Spooky Club, an organizer and a member, a fake Groq
SEARCHER = 'openai/gpt-oss-120b'
DEC = datetime(2026, 12, 22, 12)

PAGE = """84th Annual Golden Globe Awards nominations, January 10, 2027
BEST MOTION PICTURE \u2013 DRAMA: \u201cHamnet\u201d (Focus) THE QUIET HOUR (Neon) One Battle after Another
BEST PERFORMANCE BY A FEMALE ACTOR IN A MOTION PICTURE \u2013 DRAMA Jessie Buckley (\u201cHamnet\u201d) Rose Byrne (THE QUIET HOUR)
BEST MOTION PICTURE \u2013 NON-ENGLISH LANGUAGE Brazil The Secret Agent Norway Sentimental Value
BEST ORIGINAL SONG Golden, from KPop Demon Hunters; Music and Lyric by EJAE and Mark Sonnenblick. Dream As One from Avatar"""

LIST = {'announced': True, 'nominations_date': '', 'ceremony_date': '2027-01-10', 'all_categories': [], 'categories': [
    {'title': 'BEST MOTION PICTURE \u2013 DRAMA', 'nominees': [{'film': 'Hamnet'}, {'film': 'THE QUIET HOUR'}]},
    {'title': 'BEST PERFORMANCE BY A FEMALE ACTOR IN A MOTION PICTURE \u2013 DRAMA',
     'nominees': [{'film': 'Hamnet', 'who': 'Jessie Buckley'}, {'film': 'THE QUIET HOUR', 'who': 'Rose Byrne'}]},
    {'title': 'BEST MOTION PICTURE \u2013 NON-ENGLISH LANGUAGE',
     'nominees': [{'film': 'Brazil'}, {'film': 'The Secret Agent'}, {'film': 'Norway'}, {'film': 'Sentimental Value'}]},
    {'title': 'BEST ORIGINAL SONG',
     'nominees': [{'film': 'Golden', 'song': 'from KPop Demon Hunters; Music and Lyric by EJAE and Mark Sonnenblick'},
                  {'film': 'Avatar', 'song': 'Dream As One'}]}]}


@pytest.fixture
def web(club, monkeypatch):
    """The AI can search: `club['answers']` are its replies in turn (the last
    repeats), read from PAGE. The club's clock says December 22, 2026."""
    import ai
    import places
    fake = club['fake']
    fake.models_.append(SEARCHER)
    ai.refresh('test')
    fake.pages, fake.calls = [('https://goldenglobes.com/nominees', PAGE)], []
    club['answers'] = [LIST]

    def reply(model, messages, kw):
        club['asked'] = messages[-1]['content']
        return json.dumps(club['answers'].pop(0) if len(club['answers']) > 1 else club['answers'][0])
    fake.reply = reply
    monkeypatch.setattr(places, 'club_now', lambda group=None: club.get('now', DEC))
    return club


def searches(c):
    return [x for x in c['fake'].calls if x[2].get('tools')]


def draft(c, prompt, who='org'):
    return client(c[who]).post(f"/api/groups/{c['group']}/polls/draft", json={'prompt': prompt})


@pytest.mark.parametrize('prompt, want', [
    ('Golden Globes 2027', ('globes', 2027, False)), ('golden globe nominees with tv', ('globes', 2027, True)),
    ('Make a ballot for the 99th Oscars please', ('oscars', 2027, False)), ('Oscars 2031', ('oscars', 2031, False)),
    ('the academy awards', ('oscars', 2027, False)),
    ('best Oscar snubs of 1994', None), ('Oscar Isaac movies', None), ('spookiest films', None), ('Oscars 2090', None)])
def test_which_asks_are_a_whole_awards_show(club, prompt, want):
    import awards
    from app import app
    with app.app_context():
        got = awards.asked(prompt, DEC)
    assert (got and (got[0].key, *got[1:])) == want


def test_a_ballot_has_that_years_categories_and_nominees(web):
    d = draft(web, 'Golden Globes 2027').json
    assert (d['title'], d['description']) == ('Golden Globes 2027', 'The 84th Golden Globe Awards, Sunday, January 10.')
    assert (d['poll_type'], d['scoring_mode'], d['reveal'], d['closes_at']) == ('prediction', 'tiers', 'live', '2027-01-10T20:00')
    drama, actress, world, song = d['categories']
    assert [o['text'] for o in drama['options']] == ['Hamnet', 'The Quiet Hour'] and drama['title'] == 'Best Motion Picture, Drama'
    assert (actress['title'], world['title']) == ('Best Female Actor, Drama', 'Best Motion Picture, Non-English Language')
    assert [(o['text'], o['extra']['detail']) for o in actress['options']] == [('Jessie Buckley', 'Hamnet'), ('Rose Byrne', 'The Quiet Hour')]
    assert [(o['text'], o['extra']['detail']) for o in world['options']] == [('The Secret Agent', 'Brazil'), ('Sentimental Value', 'Norway')]
    assert [(o['text'], o['extra']['detail']) for o in song['options']] == [('Golden', 'KPop Demon Hunters'), ('Dream As One', 'Avatar')]


def test_its_looked_up_once_for_every_club(web):
    draft(web, 'Golden Globes 2027')
    before = len(searches(web))
    again = draft(web, 'golden globes').json
    from app import app, AwardsList
    with app.app_context():
        kept = json.loads(AwardsList.query.one().data_json)
    assert again['title'] == 'Golden Globes 2027' and kept['announced'] and len(kept['film']['categories']) == 4
    kept['film']['missing'] = []                                      # complete: nothing left to look for
    with app.app_context():
        from app import db
        AwardsList.query.one().data_json = json.dumps(kept)
        db.session.commit()
    before = len(searches(web))
    assert draft(web, 'Golden Globes 2027').status_code == 201 and len(searches(web)) == before


def test_a_name_that_isnt_on_the_page_is_never_used(web):
    made_up = {'title': 'Best Director', 'nominees': [{'film': 'Hamnet', 'who': 'Chlo\u00e9 Zhao'}, {'film': 'Invented Film', 'who': 'No One'}]}
    web['answers'] = [{**LIST, 'all_categories': ['Best Director'], 'categories': [LIST['categories'][0], made_up]}]
    d = draft(web, 'Golden Globes 2027').json
    assert [c['title'] for c in d['categories']] == ['Best Motion Picture, Drama']
    assert d['notes'] == "Couldn't confirm the nominees for Best Director. Add it by hand."


def test_nothing_from_memory_counts(web):
    web['fake'].pages = []                                            # it answered without opening a page
    r = draft(web, 'Golden Globes 2027')
    assert r.status_code == 502 and "Couldn't find the 2027 Golden Globes nominees" in r.json['error']


def test_before_nominations_it_says_when_theyre_due(web):
    web['fake'].pages = [('https://oscars.org', '99th Academy Awards 2027. Nominations will be announced January 21, 2027.')]
    web['answers'] = [{'announced': False, 'nominations_date': '2027-01-21', 'categories': []}]
    said = "The 2027 Oscars nominations aren't out yet. They're due Thursday, January 21."
    assert draft(web, 'Oscars 2027').json['error'] == said
    n = len(searches(web))
    assert draft(web, 'the oscars').json['error'] == said and len(searches(web)) == n      # no need to look again before then
    assert "aren't out yet. They usually come out in late January" in draft(web, 'Oscars 2029').json['error'] and len(searches(web)) == n
    web['now'] = datetime(2027, 1, 22, 9)
    draft(web, 'Oscars 2027')
    assert len(searches(web)) > n                                     # the day after: it looks


def test_the_ballots_on_offer(web):
    url = f"/api/groups/{web['group']}/polls/ready-made"
    assert client(web['mem']).get(url).status_code == 403
    globes, oscars = client(web['org']).get(url).json
    assert (globes['label'], globes['state'], globes['tv']) == ('Golden Globes 2027', 'unknown', True)
    assert oscars['note'] == 'Nominations usually come out in late January' and not oscars['tv']
    draft(web, 'Golden Globes 2027')
    assert client(web['org']).get(url).json[0]['note'] == 'Nominees are in'
    bot = client().get('/api/internal/polls/ready-made', query_string={'group_id': web['group']}, headers=H).json
    assert [b['prompt'] for b in bot] == ['Golden Globes 2027', 'Oscars 2027']
    web['now'] = datetime(2027, 1, 12)                                # that one's been held: next year's
    assert [b['label'] for b in client(web['org']).get(url).json] == ['Golden Globes 2028', 'Oscars 2027']


def test_a_slow_search_keeps_what_it_found(web, monkeypatch):
    """The search timing out part way still gives a ballot; with nothing found, it says so."""
    import httpx
    from groq import APITimeoutError
    first = web['fake'].reply
    web['answers'] = [{**LIST, 'all_categories': ['Best Director']}]

    def reply(model, messages, kw):
        if kw.get('tools') and len(searches(web)) > 1:
            raise APITimeoutError(request=httpx.Request('POST', 'https://api.groq.com'))
        return first(model, messages, kw)
    web['fake'].reply = reply
    d = draft(web, 'Golden Globes 2027').json
    assert len(d['categories']) == 4 and 'Best Director' in d['notes']


def test_a_past_year_is_a_plain_vote(web):
    web['fake'].pages = [('https://goldenglobes.com', PAGE.replace('84th', '80th').replace('2027', '2023'))]
    web['answers'] = [{**LIST, 'ceremony_date': '2023-01-10'}]
    d = draft(web, 'Golden Globes 2023').json
    assert (d['poll_type'], d['scoring_mode']) == ('standard', 'none') and 'closes_at' not in d


@pytest.mark.parametrize('title, tidy', [
    ('BEST PERFORMANCE BY A FEMALE ACTOR IN A SUPPORTING ROLE IN ANY MOTION PICTURE', 'Best Supporting Female Actor'),
    ('Actor in a Leading Role', 'Leading Actor'), ('BEST DIRECTOR \u2013 MOTION PICTURE', 'Best Director'),
    ('BEST TELEVISION SERIES \u2013 DRAMA', 'Best Television Series, Drama')])
def test_category_titles_are_shortened(title, tidy):
    import awards
    assert awards.tidy(title) == tidy


def test_long_credits_are_cut_to_names():
    import awards
    assert awards._people('Ed Guiney and Emma Stone, Producers') == ['Ed Guiney', 'Emma Stone']
    assert awards._people('Production Design: Jack Fisk; Set Decoration: Adam Willis') == ['Jack Fisk', 'Adam Willis']
    assert awards._short(', '.join(f'Producer Number {i}' for i in range(1, 8))).endswith(' +4')


def test_any_other_awards_poll_keeps_only_names_it_read(web):
    """Not a whole show's ballot, so the AI writes the poll: a name that isn't on its pages is left out."""
    cat = lambda title, *names: {'title': title, 'options': [{'text': n} for n in names]}
    web['answers'] = [{'title': 'BAFTA picks', 'poll_type': 'prediction', 'scoring_mode': 'single', 'categories': [
        cat('Best Film', 'Hamnet', 'The Quiet Hour', 'A Film Nobody Made'), cat('Best Actress', 'Jessie Buckley', 'Someone Else')]}]
    d = draft(web, 'BAFTA 2027 best film and best actress').json
    assert searches(web) and [(c['title'], [o['text'] for o in c['options']]) for c in d['categories']] == [('Best Film', ['Hamnet', 'The Quiet Hour'])]
    web['answers'] = [{'title': 'BAFTA picks', 'categories': [cat('Best Film', 'Nope', 'Nor This')]}]
    r = draft(web, 'BAFTA 2027 best film')
    assert r.status_code >= 400 and "Couldn't confirm those nominees" in r.json['error']
