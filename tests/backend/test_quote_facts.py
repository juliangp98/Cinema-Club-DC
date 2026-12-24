"""The original quote list, checked by hand (Dec 2026): who says each line, in which film and when that came out. The
saved list is put right once; what members added, edited or removed is left alone; and a quote's film is found by its
title and year."""
import random
import sys

import pytest

from helpers import H, client, setup_db

sys.path.insert(0, 'bot')
NAMED_RIGHT = ("I'll be back", "It can't be bargained", 'Oh, behave!')            # films listed under two names had these under the right one
WARDEN = ('Get busy living, or get busy dying.', 'The Shawshank Redemption')


def first_listed():
    """The original list as it was before the check: today's, with quote_facts' corrections undone."""
    import quote_facts as Q
    import quotes
    titles = {}
    for old, new in Q.FILMS.items():
        titles.setdefault(new, []).append(old)
    by_line = {line: (film, before) for line, film, before, _ in Q.SPEAKERS}
    wording = {after: line for (line, _, _), after in Q.WORDING.items()}
    out = []
    for e in quotes.seed_entries():
        film, who = by_line.get(e['text'], (e['movie'], e['character']))
        if e['text'] not in by_line and e['movie'] in titles and not e['text'].startswith(NAMED_RIGHT):
            film = titles[e['movie']][0]
        out.append({'text': wording.get(e['text'], e['text']), 'movie': film, 'character': who})
    return out


@pytest.fixture
def before():
    """A site with the list as it was first saved, and the check still to run."""
    from app import app, db, BotSetting, Quote
    setup_db()
    with app.app_context():
        Quote.query.delete()
        db.session.query(BotSetting).filter_by(key='quotes_checked_done').delete()
        db.session.add_all(Quote(text=e['text'], movie=e['movie'], character=e['character'] or None) for e in first_listed())
        db.session.commit()


def rows():
    from app import Quote
    return {q.text: (q.movie, q.character, q.year) for q in Quote.query.filter_by(deleted_at=None)}


def test_the_saved_list_ends_up_as_the_bots_own(before, capsys):
    import quote_facts
    import quotes
    from app import app
    with app.app_context():
        old = rows()
        quote_facts.put_right()
        now = rows()
        assert now == {e['text']: (e['movie'], e['character'] or None, quote_facts.YEARS[e['movie']]) for e in quotes.seed_entries()}
        assert '29 speakers, 27 film names, 1 wording, 303 given' in capsys.readouterr().out
        assert old[WARDEN[0]] == ('The Shawshank Redemption', 'Andy/Red', None) and now[WARDEN[0]][1] == 'Andy'
        assert now["You've got red on you."] == ('Shaun of the Dead', None, 2004)
        assert now['Hakuna matata. It means no worries.'] == ('The Lion King', 'Timon', 1994)
        quote_facts.put_right()                                         # the next start: nothing left to do
        assert rows() == now and 'put right' not in capsys.readouterr().out


def test_what_members_did_is_left_alone(before):
    import quote_facts
    from app import app, db, Quote, _utcnow_naive
    with app.app_context():
        q = lambda text: Quote.query.filter_by(text=text).first()
        edited, removed, retyped = q('Klaatu barada nikto.'), q('Get your ass to Mars.'), q("I'm finished.")
        edited.updated_at = removed.deleted_at = _utcnow_naive()
        retyped.character, retyped.updated_at = 'Daniel', _utcnow_naive()
        db.session.add_all([Quote(text="There's so much room for activities!", movie='Step Brothers', character='Dale', group_id=1, added_by=1),
                            Quote(text='Take the cannoli.', movie='Anchorman', character='Ron/Brick', group_id=1, added_by=1)])
        db.session.commit()
        quote_facts.put_right()
        assert (edited.character, edited.year) == ('Klaatu', None)
        assert (removed.character, removed.year, retyped.character) == ('Douglas Quaid', None, 'Daniel')
        assert (q('Take the cannoli.').movie, q('Take the cannoli.').year) == ('Anchorman', None)
        ours = q("There's so many activities!")                         # the club has the right wording: not twice
        assert (ours.character, ours.year) == ('Brennan', 2008)
        assert Quote.query.filter_by(text="There's so much room for activities!").count() == 1


def test_no_copy_no_change(before, monkeypatch, tmp_path):
    import backup
    import quote_facts
    from app import app, db, BotSetting
    asked = []
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path))
    monkeypatch.setattr(backup, 'save', lambda kind, now=None: asked.append(kind))        # it fails
    with app.app_context():
        old = rows()
        quote_facts.put_right()
        assert rows() == old and asked == ['before-update'] * 2 and not db.session.get(BotSetting, 'quotes_checked_done')
        monkeypatch.setattr(backup, 'save', lambda kind, now=None: 'copy' if now else None)      # its name's taken this second
        quote_facts.put_right()
        assert rows() != old and db.session.get(BotSetting, 'quotes_checked_done')


def test_every_film_on_the_list_has_its_year():
    import quote_facts as Q
    import quotes
    entries = quotes.seed_entries()
    assert {e['movie'] for e in entries} == set(Q.YEARS)
    assert not {e['movie'] for e in entries} & set(Q.FILMS)                                    # none under its old name
    assert not [e for e in entries if '/' in (e['character'] or '')]


def test_a_new_install_gets_the_years(monkeypatch):
    import quote_facts
    import quotes
    from app import app, db, Quote
    setup_db()
    with app.app_context():
        Quote.query.delete()
        db.session.commit()
    r = client().post('/api/internal/quotes/seed', json={'quotes': quotes.seed_entries()}, headers=H).get_json()
    assert r == {'seeded': 303, 'skipped': []}
    with app.app_context():
        assert Quote.query.filter_by(movie='Dune').one().year == 2021 and not Quote.query.filter_by(year=None).count()
        before = rows()
        db.session.execute(db.text("DELETE FROM bot_setting WHERE key = 'quotes_checked_done'"))
        db.session.commit()
        quote_facts.put_right()
        assert rows() == before


def film(title, year, votes):
    from film_pool import Film
    return Film(key=f'tmdb:{title}{year}', title=title, year=year, genres=frozenset(), votes=votes)


def test_a_quotes_film_is_found_by_title_and_year():
    import quote_facts as Q
    from app import Quote
    titles = Q.by_title([film('Planet of the Apes', 2001, 4665), film('Planet of the Apes', 1968, 4246), film('Dune', 1984, 3689),
                         film('Amélie', 2002, 9000), film('Heat', 1995, 7000)])
    of = lambda movie, year=None: getattr(Q.film_of(Quote(text='x', movie=movie, year=year), titles), 'year', None)
    assert (of('Planet of the Apes', 1968), of('Planet of the Apes')) == (1968, 2001)        # a member's has no year: the best known
    assert (of('Dune', 2021), of('Amélie', 2001), of('Amelie', 2001)) == (None, 2002, 2002)     # not the other Dune; a year off is it
    assert of('White Heat', 1949) is None and of(None) is None


def test_long_lines_and_the_paraphrase_stay_in_chat(monkeypatch):
    import quote_facts as Q
    import quotes
    import quizzes
    import questions
    from app import app, Group, Quote
    setup_db()
    out = [e['text'] for e in quotes.seed_entries() if not Q.for_games(Quote(**e))]
    assert len(out) == 6 and sum(len(t) > 300 for t in out) == 5
    c = {'quotes': [Quote(id=i, text=t, movie='Dune', character='Paul', year=2021) for i, t in enumerate(out)], 'recent': set(), 'everyone': []}
    assert questions.KINDS['quote'].make(random.Random(1), c) is None
    monkeypatch.setattr(Quote, 'seen_by', classmethod(lambda cls, group_id: c['quotes']))
    monkeypatch.setattr(quizzes, '_films', lambda group: 1 / 0)                              # it never gets as far as a film
    with app.app_context():
        assert quizzes._ws_start(Group.query.first(), random.Random(1)) is None


def test_a_quote_moved_to_another_film_loses_the_year():
    from app import app, db, GroupMembership, Quote, User
    setup_db()
    with app.app_context():
        u = User(name='Ana', email='ana@quotes.test', is_active=True)
        db.session.add(u)
        db.session.flush()
        db.session.add(GroupMembership(user_id=u.id, group_id=1, status='active', role='member'))
        u.discord_user_id = '9777'
        q = Quote(text='A line of ours.', movie='Dune', character='Paul', year=2021)
        db.session.add(q)
        db.session.commit()
        qid, who = q.id, u.discord_user_id
    put = lambda **f: client().put(f'/api/internal/quotes/{qid}', json={'discord_user_id': who, 'group_id': 1, **f}, headers=H)
    year = lambda: db.session.get(Quote, qid).year
    with app.app_context():
        assert put(text='A line of ours!', movie='Dune', character='Paul').status_code == 200 and year() == 2021
        db.session.expire_all()
        assert put(text='A line of ours!', movie='Arrakis', character='Paul').status_code == 200
        db.session.expire_all()
        assert year() is None
