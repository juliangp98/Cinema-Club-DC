"""A decided challenge, question by question: what was asked, the film it was about, the right answer, and what everyone
said. For its page and its screen in Discord (of), and for the card anyone in the club can post (for_channel)."""
import challenges
import question_pictures
import questions

def of(ch):
    """[{round, kind, label, winners: [user id], questions}] for a challenge that's been decided. A question:
    {q, what, prompt, answer, picture: {title, poster_url}, answers: {user id: {right, points, ms, timeout, said, how}}}.
    `what`: which kind of trivia question; `said`: what they answered, in words, when it was wrong; `how`: how they connected two films ("through 2 people")."""
    state = challenges._state(ch)
    answers = {p.user_id: {(a.get('r', 0), a['q']): a for a in challenges._progress(p).get('answers', [])} for p in challenges.in_game(ch)}
    won, out = challenges.games_won(ch, state), []
    for r, rd in enumerate(challenges.rounds(ch)):
        kind, qs = rd['kind'], challenges._made(state, r)
        asked = sorted({q for by in answers.values() for (rr, q) in by if rr == r and (kind == 'higher_lower' or q < len(qs))})
        out.append({'round': r, 'kind': kind, 'label': challenges.label(kind), 'winners': won[r] if r < len(won) else [],
                    'questions': [_question(kind, state, r, i, qs, {uid: by[(r, i)] for uid, by in answers.items() if (r, i) in by}) for i in asked]})
    return out


def _question(kind, state, r, i, qs, answers):
    if kind == 'higher_lower':
        about, words = _higher_lower(*state['chains'][str(r)][i:i + 2])
    elif kind == 'trivia':
        about, words = _trivia(qs[i])
    elif kind == challenges.CONNECT:
        about, words = _connect(qs[i]), lambda choice: None
    else:
        about, words = _quiz(kind, qs[i])
    said = lambda a: None if a['right'] or a['timeout'] or a.get('choice') is None else words(a['choice'])
    return {'q': i, **about, 'answers': {str(uid): {**{k: a[k] for k in ('right', 'points', 'ms', 'timeout')}, 'said': said(a), 'how': a.get('how')}
                                         for uid, a in answers.items()}}


def _higher_lower(before, film):
    about = {'what': None, 'prompt': f"{film['title']}: before or after {before['title']} ({before['year']})?",
             'answer': f"{'Before' if film['year'] < before['year'] else 'After'}, {film['year']}", 'picture': _picture(film)}
    return about, lambda choice: {'before': 'Before', 'after': 'After'}.get(choice)


def _connect(q):
    named = lambda f: f"{f['title']} ({f['year']})"
    return {'what': None, 'prompt': f"From {named(q['from'])} to {named(q['to'])}", 'picture': _picture(q['from']),
            'answer': ' → '.join(x.get('name') or x['title'] for x in q['way'][1:-1])}


def _trivia(q):
    kind, answer = questions.KINDS.get(q['kind']), questions.in_words(q, q['answer'])
    shown = question_pictures.show([_of_the_answer(q)])
    return ({'what': kind and kind.label, 'prompt': q['prompt'], 'answer': answer,
             'picture': {'title': shown[0]['of'], 'poster_url': shown[0]['url']} if shown else {'title': answer, 'poster_url': None}},
            lambda choice: questions.in_words(q, choice))


def _of_the_answer(q):
    """What to show beside a trivia question once it's over: the right choice's own picture (to put in order, the one that
    comes first), the photo it was about, or its film's poster."""
    show = q.get('show') or {}
    if show.get('beside'):
        return show['beside'][questions.order_of(q['answer'], len(q['options']))[0] if q.get('shape') == questions.ORDER else q['answer']]
    photo = [ref for ref in [*(show.get('above') or ()), *(show.get('after') or ())] if ref.startswith('person:')]
    return photo[0] if photo else f"film:{q['movie_id']}" if q.get('movie_id') else f"tmdb:{q['tmdb_id']}" if q.get('tmdb_id') else 'film:0'


def _quiz(kind, q):
    prompt = {'who_said': f"“{q.get('quote')}”", 'emoji': q.get('emojis')}.get(kind)
    options = q.get('options') or []
    return ({'what': None, 'prompt': prompt, 'answer': options[q['answer']], 'picture': _picture(q.get('film') or {})},
            lambda choice: options[choice] if isinstance(choice, int) and 0 <= choice < len(options) else None)


def _picture(film):
    return {'title': film.get('title'), 'poster_url': film.get('poster_url')}


def for_channel(ch, names):
    """The same for the card in the channel: who got each one by the names the bot may say (`names`: {user id: name or
    None}), and nobody's wrong answers."""
    named = lambda ids: [names.get(uid) for uid in ids]
    return [{**{k: game[k] for k in ('kind', 'label')}, 'winners': named(game['winners']),
             'questions': [{**{k: q[k] for k in ('what', 'prompt', 'answer', 'picture')},
                            'right': named([int(uid) for uid, a in q['answers'].items() if a['right']])} for q in game['questions']]}
            for game in of(ch)]
