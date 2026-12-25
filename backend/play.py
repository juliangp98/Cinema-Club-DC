"""What there is to play in a club today (R10 Play): one summary for the
feed's rail (desktop) and chip strip (phones), the Play page's header and
Discord's /play — today's trivia, this month's bingo, polls waiting for your
vote, and your kernels."""
from datetime import timedelta


def summary(group, user):
    """{puzzle, trivia, bingo, polls, closest, kernels, todo, takes_part} for `user` in `group`. trivia /
    bingo are None when the club has them off. Somebody read-only takes no part, so nothing's waiting on them."""
    import bingo
    import kernels
    import trivia
    from app import latest_results, only_looks_on, open_polls
    joins = not only_looks_on(user, group.id)
    out = {'trivia': None, 'bingo': None, 'takes_part': joins}

    t = trivia.today_for(group, user)
    if t.get('enabled'):
        q = t.get('question')
        out['trivia'] = {'daily': t['daily'], 'anytime': t['anytime'],
                         'to_answer': bool(joins and q and not q.get('mine')), 'waiting': bool(joins and t.get('waiting')),
                         'answered': bool(q and q.get('mine')), 'correct': bool(q and (q.get('mine') or {}).get('correct'))}

    import puzzles
    out['puzzle'], out['puzzle_on'] = puzzles.waiting(user, group), bool(group.puzzle_enabled)
    if group.bingo_enabled:
        card = bingo.card_for(group)
        p = bingo.progress(card, user.id)
        out['bingo'] = {'month_label': bingo.month_bounds(card.month)[0].strftime('%B'), 'filled': p['filled'],
                        'line': bool(p['line_at']), 'full': bool(p['full_at']),
                        'cells': [i == bingo.FREE or bool(cell and cell[2]) for i, cell in enumerate(p['squares'])]}

    polls = out['polls'] = open_polls(group.id, user.id, 5)
    done = latest_results(group.id, timedelta(days=7))
    out['poll_results'] = {'id': done.id, 'title': done.title} if done else None

    import challenges
    import tournaments
    out['challenges'] = None
    mine = [c for c in challenges.visible(group.id, user.id) if c.status == 'open' and challenges.player(c, user.id)]
    cups = [t for t in tournaments.visible(group.id, user.id) if t.status in ('open', 'running') and tournaments.player(t, user.id)]
    if group.challenges_enabled or mine or cups:      # invites waiting for you, and challenges where it's your turn: switched off, the ones that had begun go on

        def brief(c):                                 # a tournament's match: "Winners' round 1"
            t = challenges._tournament_of(c)
            others = [p.user.name for p in c.players if p.user_id != user.id and p.user
                      and p.status not in ('declined', 'expired')]
            return {'id': c.id, 'game': t['match'] if t else challenges.label(c.kind),
                    'by': c.creator.name if c.creator else None,
                    'against': ', '.join(others[:3]) + (f' and {len(others) - 3} more' if len(others) > 3 else '')}
        out['challenges'] = {'on': bool(group.challenges_enabled), 'invites': [brief(c) for c in mine if challenges.player(c, user.id).status == 'invited'],
                             'your_turn': [brief(c) for c in mine if challenges.player(c, user.id).status == 'accepted'],
                             'tournaments': [{'id': t.id, 'title': tournaments.title(t), 'by': t.creator.name if t.creator else None}
                                             for t in cups if t.status == 'open' and tournaments.player(t, user.id).status == 'invited']}

    import closest
    out['closest'] = closest.waiting(group, user)

    k = kernels.breakdown(user.id, group.id)
    out['kernels'] = {'kernels': k['kernels'], **{part: k[part] for part in kernels.PARTS},
                      'allowance': kernels.allowance(user.id), 'today': kernels.left_today(user, group) if joins else None}
    out['todo'] = (int(bool(out['trivia'] and out['trivia']['to_answer'])) + int(bool(joins and out['puzzle'] and not out['puzzle']['done']))
                   + int(bool(joins and out['closest'] and not out['closest']['guessed']))
                   + sum(1 for p in polls if joins and not p['you_voted'])
                   + (sum(len(out['challenges'][k]) for k in ('invites', 'your_turn', 'tournaments')) if out['challenges'] else 0))
    return out
