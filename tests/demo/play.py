"""The whole Play demo, acted out: members play on the site (its API, signed in as them) and in Discord
(the bot's real commands and buttons through the test harness, with a pretend #movies that records
what's posted). Challenges, tournaments, polls, every solo game, records. It says what it checked.

    tests/.venv/bin/python tests/demo/play.py [scene ...]    # A to L; none named: all of them

Nothing reaches Discord, email or push (settings.py). Guess the still and Guess from the reviews ask
TMDB, so they need DEMO_TMDB=1; Emoji plot needs the AI, so it's left out."""
import asyncio
import json
import sys
import traceback
from datetime import timedelta

from settings import DISCORD, GROUP as G, GUILD, TMDB, U

from app import _utcnow_naive, app, db  # noqa: E402
from helpers import FakeInteraction, client, items_of, patch_bot, patch_bot_api, press  # noqa: E402
from test_bot_shares import Channel  # noqa: E402

NAMES = {v: k.title() for k, v in U.items()}
results = []


def say(text=''):
    print(text, flush=True)


def check(what, ok, detail=''):
    results.append((what, bool(ok)))
    say(f"  {'✓' if ok else '✗'} {what}{f'  ({detail})' if detail else ''}")


def site(who):
    return client(U[who])


def discord(who):
    return FakeInteraction(DISCORD[who], who)


def run(coro):
    return asyncio.run(coro)


def ids(view):
    return [getattr(i, 'custom_id', None) for i in items_of(view)]


def text_of(kw):
    e = kw.get('embed')
    return ' '.join(filter(None, [kw.get('content'), e and e.title, e and e.description,
                                  *([f'{f.name} {f.value}' for f in e.fields] if e else [])]))


def balance(who):
    import stakes
    with app.app_context():
        return stakes.available(U[who], G)


def share_challenges(who, value):
    """Sets whether a member may be named in challenge posts; returns what it was."""
    from app import User, set_share_pref, share_prefs
    with app.app_context():
        u = db.session.get(User, U[who])
        was = share_prefs(u)['challenge']
        set_share_pref(u, 'challenge', value)
        db.session.commit()
        return was


def kernels_total(who):
    r = site(who).get(f'/api/kernels?group_id={G}').json
    return r['kernels']


def setup():
    """The bot starts: its home server is the club's (a made-up id), the
    members who linked Discord are in it, and #movies is a fake channel."""
    import discord_servers
    from app import Group, User
    with app.app_context():
        for who, did in DISCORD.items():
            db.session.get(User, U[who]).discord_user_id = str(did)
        g = db.session.get(Group, G)
        g.challenges_enabled = True
        db.session.commit()
        discord_servers.adopt_home(GUILD, '901', 'Demo server', 'movies')
    bot = patch_bot_api()
    from helpers import all_linked_present
    all_linked_present()
    ch = Channel()
    patch_bot(movies_channel=lambda: ch, channel_for=lambda gid=None: ch)
    return bot, ch


# ─── Playing a challenge ──────────────────────────────────────────────────────

def truth(cid, uid):
    """The right choice for this player's current question."""
    from app import Challenge, ChallengePlayer
    with app.app_context():
        ch = db.session.get(Challenge, cid)
        p = ChallengePlayer.query.filter_by(challenge_id=cid, user_id=uid).one()
        prog, state = json.loads(p.progress_json or '{}'), json.loads(ch.state_json)
        r, i = prog.get('r', 0), prog.get('i', 0)
        if str(r) in (state.get('chains') or {}):
            chain = state['chains'][str(r)]
            return 'before' if chain[i + 1]['year'] < chain[i]['year'] else 'after'
        return state['sets'][str(r)][i]['answer']


def wrong(choice):
    return {'before': 'after', 'after': 'before'}.get(choice, (choice + 1) % 4 if isinstance(choice, int) else choice)


def play_site(who, cid, pattern):
    """Answer on the site: pattern 'RRW…' (right / wrong / 'T' let the clock run out)."""
    c, n = site(who), 0
    while True:
        q = c.get(f'/api/challenges/{cid}/play').json.get('question')
        if not q:
            return n
        mark = pattern[n] if n < len(pattern) else 'R'
        if mark == 'T':
            backdate(cid, U[who])
            n += 1
            continue
        t = truth(cid, U[who])
        r = c.post(f'/api/challenges/{cid}/play', json={'choice': t if mark == 'R' else wrong(t)})
        assert r.status_code == 200, r.json
        n += 1


def play_discord(bot, who, cid, pattern):
    """Answer in Discord: ▶ Play, then the answer buttons, as `who`."""
    it = press(bot.ChallengeButton, f'chal:play:{cid}', discord(who))
    n, last = 0, it.last
    while True:
        view = last[2].get('view')
        answers = [i for i in ids(view) if (i or '').startswith(f'chans:{cid}:')]
        if not answers:
            return n, last
        mark = pattern[n] if n < len(pattern) else 'R'
        t = truth(cid, U[who])
        choice = t if mark == 'R' else wrong(t)
        q = answers[0].split(':')[2]
        last = press(bot.ChallengeAnswer, f'chans:{cid}:{q}:{choice}', discord(who)).last
        n += 1


def backdate(cid, uid, seconds=40):
    """The question on screen has been up longer than its 30 seconds."""
    from app import ChallengePlayer
    with app.app_context():
        p = ChallengePlayer.query.filter_by(challenge_id=cid, user_id=uid).one()
        prog = json.loads(p.progress_json or '{}')
        prog['shown_at'] = (_utcnow_naive() - timedelta(seconds=seconds)).isoformat()
        p.progress_json = json.dumps(prog)
        db.session.commit()


def challenge(who, cid):
    return site(who).get(f'/api/challenges/{cid}').json


def past_deadline(model, oid):
    import app as a
    with app.app_context():
        x = db.session.get(getattr(a, model), oid)
        x.closes_at = _utcnow_naive() - timedelta(minutes=1)
        db.session.commit()


# ─── Scenes ───────────────────────────────────────────────────────────────────

def scene_cross(bot, chan):
    say('\n▶ A. Started on the site, accepted, backed and played in Discord; Dee finishes on the site')
    before = {w: balance(w) for w in ('dee', 'ana', 'ben', 'cam')}
    anas_choice = share_challenges('ana', 'never')
    r = site('dee').post('/api/challenges', json={'group_id': G, 'visibility': 'club', 'kind': 'trivia', 'opponents': [U['ana']], 'stake': 2,
                                                  'questions': 3, 'deadline': 'tonight', 'reveal': 'live', 'announce': 'now'})
    check('Dee starts a Trivia challenge on the site (2 🍿 each)', r.status_code == 201, r.json.get('error'))
    cid = r.json['id']
    asyncio.run(bot.share_loop.coro())
    post = chan.last()
    check('its post goes up in #movies, naming no one who said not to',
          post.embed and 'Dee' in post.embed.title and 'Ana' not in f'{post.content} {post.embed.title} {post.embed.description}',
          post.embed and post.embed.title)
    share_challenges('ana', anas_choice)
    it = press(bot.ChallengeButton, f'chal:accept:{cid}', discord('ana'))
    check('Ana accepts in Discord', "You're in" in text_of(it.last[2]), text_of(it.last[2])[:80])
    it = press(bot.ChallengeBet, f'chbet:{cid}:{U["ana"]}:2', discord('ben'))
    check('Ben backs Ana with 2 🍿 in Discord', 'backing' in text_of(it.last[2]).lower() or 'backed' in (it.last[1] or '').lower(),
          (it.last[1] or text_of(it.last[2]))[:90])
    r = site('cam').post(f'/api/challenges/{cid}/back', json={'user_id': U['dee'], 'amount': 1})
    check('Cam tries to back Dee on the site (Cam is below zero)', r.status_code in (200, 400), r.json.get('error') or 'backed')
    n, last = play_discord(bot, 'ana', cid, 'RWR')
    check('Ana plays all 3 in Discord (2 right)', n == 3 and "You've played" in text_of(last[2]), text_of(last[2])[:90])
    c = challenge('dee', cid)
    check('the site shows Ana finished, live scores', any(p['user']['id'] == U['ana'] and p['status'] == 'finished'
                                                          for p in c['players']))
    say(f'    → Dee plays it in the browser: http://localhost:5173/challenges/{cid}')
    return cid, before


def scene_discord_start(bot, chan):
    say('\n▶ B. Started in Discord (/play challenge start), Dee plays on the site; a question times out in Discord')
    from discord import app_commands
    it = discord('ben')
    run(bot.challenge_start.callback(it, game=app_commands.Choice(name='Higher or lower', value='higher_lower'),
                                     opponent=type('M', (), {'id': DISCORD['dee'], 'display_name': 'Dee', 'name': 'dee', 'bot': False})(),
                                     stake=1, questions=None))
    kw = it.last[2]
    check('Ben starts Higher or lower vs Dee in Discord (1 🍿)', 'Challenge sent' in text_of(kw), text_of(kw)[:90])
    cid = int(kw['embed'].url.rsplit('/', 1)[1])
    r = site('dee').post(f'/api/challenges/{cid}/respond', json={'accept': True})
    check('Dee accepts on the site', r.status_code == 200 and r.json['you']['status'] == 'accepted')
    n = play_site('dee', cid, 'RRW')
    check('Dee plays on the site: 2 right, then a miss ends her run', n == 3)
    it = press(bot.ChallengeButton, f'chal:play:{cid}', discord('ben'))
    backdate(cid, U['ben'])
    n, last = play_discord(bot, 'ben', cid, 'R')
    c = challenge('ben', cid)
    me = next(p for p in c['players'] if p['user']['id'] == U['ben'])
    check("Ben's first question ran out of time in Discord: it counts as a miss", c['status'] == 'done' and me['score'] == 0,
          f"status {c['status']}, Ben {me['score']}")
    win = [p['user']['name'] for p in c['players'] if p.get('winner')]
    check('Dee wins it', win == ['Dee'], str(win))
    return cid


def scene_tie(bot, chan):
    say('\n▶ C. A tie: same score, the pot splits')
    r = site('ana').post('/api/challenges', json={'group_id': G, 'visibility': 'club', 'kind': 'trivia', 'opponents': [U['ben']], 'stake': 2,
                                                  'questions': 2, 'deadline': 'tonight'})
    cid = r.json['id']
    site('ben').post(f'/api/challenges/{cid}/respond', json={'accept': True})
    play_site('ana', cid, 'RR')
    play_site('ben', cid, 'RR')
    c = challenge('ana', cid)
    nets = {p['user']['name']: p.get('net') for p in c['players']}
    check('both right on both: a shared win, each gets their stake back', c['status'] == 'done' and set(nets.values()) == {0},
          str(nets))
    return cid


def scene_forfeit(bot, chan):
    say("\n▶ D. Past the deadline: who didn't answer the invite expires, who didn't play forfeits")
    r = site('ana').post('/api/challenges', json={'group_id': G, 'visibility': 'club', 'kind': 'trivia', 'opponents': [U['ben'], U['cam'], U['morgan']],
                                                  'stake': 0, 'questions': 2, 'deadline': 'hour'})
    cid = r.json['id']
    site('ben').post(f'/api/challenges/{cid}/respond', json={'accept': True})
    press(bot.ChallengeButton, f'chal:accept:{cid}', discord('cam'))
    play_site('ana', cid, 'RR')
    play_site('ben', cid, 'RW')
    past_deadline('Challenge', cid)
    import challenges
    with app.app_context():
        challenges.settle_due()
    c = challenge('ana', cid)
    st = {p['user']['name']: p['status'] for p in c['players']}
    check('decided at the deadline: Cam forfeits, Morgan expired, Ana wins',
          c['status'] == 'done' and st.get('Cam') == 'forfeit' and st.get('Admin', st.get('Morgan')) == 'expired'
          and [p['user']['name'] for p in c['players'] if p.get('winner')] == ['Ana'], str(st))
    return cid


def scene_refund(bot, chan):
    say('\n▶ E. Called off: the stake and the backing go back')
    before = {w: balance(w) for w in ('dee', 'ben')}
    r = site('dee').post('/api/challenges', json={'group_id': G, 'visibility': 'club', 'kind': 'trivia', 'opponents': [U['ana']], 'stake': 2,
                                                  'questions': 2, 'deadline': 'tonight'})
    cid = r.json['id']
    site('ben').post(f'/api/challenges/{cid}/back', json={'user_id': U['dee'], 'amount': 1})
    mid = {w: balance(w) for w in ('dee', 'ben')}
    press(bot.ChallengeButton, f'chal:decline:{cid}', discord('ana'))
    c = challenge('dee', cid)
    after = {w: balance(w) for w in ('dee', 'ben')}
    check('Ana declines in Discord: called off', c['status'] == 'cancelled', c['status'])
    check("Dee's 2 🍿 and Ben's 1 🍿 backing were held, then came back", mid['dee'] == before['dee'] - 2
          and mid['ben'] == before['ben'] - 1 and after == before, f'before {before}, held {mid}, after {after}')


def scene_tournament(bot, chan):
    say('\n▶ F. A tournament started in Discord: 5 players (byes), accepted on both sides, a forfeit, a champion')
    from discord import app_commands
    m = lambda who: type('M', (), {'id': DISCORD[who], 'display_name': who.title(), 'name': who, 'bot': False})()
    it = discord('ana')
    run(bot.tournament_start.callback(it, fmt=app_commands.Choice(name='Double elimination', value='double'),
                                      game=app_commands.Choice(name='Trivia', value='trivia'), player=m('ben'), player2=m('dee'),
                                      player3=m('cam'), player4=m('morgan'), questions=1, entry=0,
                                      prizes=app_commands.Choice(name='60/30/10', value='top3')))
    kw = it.last[2]
    check('Ana starts a double elimination in Discord', 'Tournament set up' in text_of(kw), text_of(kw)[:90])
    tid = int(kw['embed'].url.rsplit('/', 1)[1])
    press(bot.TournamentButton, f'tour:accept:{tid}', discord('ben'))
    press(bot.TournamentButton, f'tour:accept:{tid}', discord('morgan'))
    site('dee').post(f'/api/tournaments/{tid}/respond', json={'accept': True})
    site('cam').post(f'/api/tournaments/{tid}/respond', json={'accept': True})
    t = site('ana').get(f'/api/tournaments/{tid}').json
    check('everyone answered (2 in Discord, 2 on the site): it starts by itself', t['status'] == 'running', t['status'])
    matches = lambda t: [m for part in t['bracket'].values() for m in part]
    byes = [m for m in t['bracket']['winners'] if m['round'] == 1 and m['status'] == 'bye']
    check('5 players: the bracket fills to 8, three get a bye', len(byes) == 3, f"{len(matches(t))} matches, {len(byes)} byes")
    forfeited, rounds = False, 0
    import challenges
    while t['status'] == 'running' and rounds < 30:
        rounds += 1
        open_ = [x for x in matches(t) if x['status'] == 'open' and x['challenge_id']]
        if not open_:
            break
        x = open_[0]
        cid = x['challenge_id']
        c = site('ana').get(f'/api/challenges/{cid}').json
        players = [p['user']['id'] for p in c['players']]
        who = {v: k for k, v in U.items()}
        if not forfeited:                                    # the first match: one side never plays
            play_site(who[players[0]], cid, 'R')
            past_deadline('Challenge', cid)
            with app.app_context():
                challenges.settle_due()
            forfeited = True
            say(f"    {NAMES[players[1]]} never played their match: forfeit")
        else:
            for i, uid in enumerate(players):
                if who[uid] in ('ben', 'morgan'):
                    play_discord(bot, who[uid], cid, 'R' if i == 0 else 'W')
                else:
                    play_site(who[uid], cid, 'R' if i == 0 else 'W')
        t = site('ana').get(f'/api/tournaments/{tid}').json
    places = {p['user']['name']: p['place'] for p in t['players'] if p['place']}
    check('played through to a champion, places for everyone', t['status'] == 'done' and 1 in places.values(),
          f"{t['status']} after {rounds} matches, places {places}")
    asyncio.run(bot.share_loop.coro())
    return tid


def scene_short_tournament(bot, chan):
    say('\n▶ G. A tournament short of players at the deadline: called off, entries and backing refunded')
    before = {w: balance(w) for w in ('dee', 'ana', 'ben')}
    r = site('dee').post('/api/tournaments', json={'group_id': G, 'format': 'round_robin', 'kind': 'trivia',
                                                   'players': [U['ana']], 'seats': 1, 'stake': 1, 'questions': 1,
                                                   'deadline': 'hour'})
    check('Dee starts a round robin: Ana invited, one open seat, 1 🍿 entry', r.status_code == 201, r.json.get('error'))
    tid = r.json['id']
    press(bot.TournamentButton, f'tour:accept:{tid}', discord('ana'))
    r = site('ben').post(f'/api/tournaments/{tid}/back', json={'user_id': U['ana'], 'amount': 1})
    check('Ben backs Ana to win it', r.status_code == 200, r.json.get('error'))
    past_deadline('Tournament', tid)
    import tournaments
    with app.app_context():
        tournaments.start_due()
    t = site('dee').get(f'/api/tournaments/{tid}').json
    after = {w: balance(w) for w in ('dee', 'ana', 'ben')}
    check('the seat never filled: called off', t['status'] == 'cancelled', t['status'])
    check('entries and backing all came back', after == before, f'before {before}, after {after}')


def scene_poll(bot, chan):
    say('\n▶ H. A live prediction poll: posted, voted on both sides, answers called in Discord and on the site')
    asyncio.run(bot.share_loop.coro())                        # earlier scenes' posts go up first
    a = site('morgan')
    p = a.post(f'/api/groups/{G}/polls', json={
        'title': 'Election night (demo)', 'announce': 'now', 'poll_type': 'prediction', 'scoring_mode': 'single',
        'reveal': 'live', 'live_discord': 'both',
        'categories': [{'title': 'Senate: PA', 'options': [{'text': 'Red'}, {'text': 'Blue'}]},
                       {'title': 'Governor: VA', 'options': [{'text': 'Red'}, {'text': 'Blue'}]},
                       {'title': 'House', 'options': [{'text': 'Red'}, {'text': 'Blue'}]}]}).json
    check('Morgan (admin) makes a live poll on the site', p.get('id'), p.get('error'))
    pid = p['id']
    asyncio.run(bot.share_loop.coro())
    post = chan.last()
    check("its post goes up in #movies", post.embed and 'Election night' in (post.embed.title or ''), post.embed and post.embed.title)
    cats = p['categories']
    site('dee').post(f'/api/polls/{pid}/vote', json={'votes': [{'category_id': cats[0]['id'], 'option_id': cats[0]['options'][1]['id']},
                                                               {'category_id': cats[1]['id'], 'option_id': cats[1]['options'][0]['id']}]})
    it = discord('ana')
    run(bot.poll_vote_cmd.callback(it, poll=str(pid)))
    view = it.last[2].get('view') if len(it.last) > 2 else None
    sel = next((i for i in items_of(view) if isinstance(getattr(i, 'options', None), list) and (i.custom_id or '').startswith('vote:s:')), None)
    if sel:
        blue = next(o.value for o in sel.options if 'Blue' in o.label)
        press(bot.VoteSelect, sel.custom_id, discord('ana'), item=sel, values=[blue])
    me = site('ana').get(f'/api/polls/{pid}').json
    check('Ana votes Blue for Senate: PA in Discord (and skips the rest)',
          me['categories'][0].get('user_vote', {}) and me['categories'][0]['user_vote']['option_id'] == cats[0]['options'][1]['id'])
    it = discord('morgan')
    run(bot.poll_answers_cmd.callback(it, poll=str(pid)))
    sel = next(i for i in items_of(it.last[4] if len(it.last) > 4 else it.last[2].get('view')) if (i.custom_id or '').startswith('pollans:'))
    blue = next(o.value for o in sel.options if 'Blue' in o.label)
    press(bot.AnswerSelect, sel.custom_id, discord('morgan'), item=sel, values=[blue])
    asyncio.run(bot.share_loop.coro())
    call = chan.last()
    check('Morgan calls Senate: PA in Discord: a reply goes up under the poll, no pings',
          call is not post and call.embed and 'Senate: PA' in call.embed.title, call.embed and call.embed.title)
    a.put(f"/api/polls/{pid}/categories/{cats[1]['id']}/winner", json={'option_id': cats[1]['options'][1]['id']})
    asyncio.run(bot.share_loop.coro())
    check('Governor: VA called on the site: its reply follows', 'Governor' in (chan.last().embed.title or ''), chan.last().embed.title)
    it = discord('morgan')
    run(bot.poll_answers_cmd.callback(it, poll=str(pid)))
    fin = [i for i in ids(it.last[4] if len(it.last) > 4 else it.last[2].get('view')) if (i or '').startswith('pollrun:finalize')]
    if fin:
        press(bot.RunButton, fin[0], discord('morgan'))
    res = site('dee').get(f'/api/polls/{pid}').json
    check('finalized in Discord with House never called (it scores nothing)', res['status'] == 'scored', res['status'])
    check("Dee's score: 1 of the 2 called (Senate right, Governor wrong)",
          (res.get('your_score') or {}).get('correct') == 1 and res['your_score']['total'] == 2, str(res.get('your_score')))
    ana = site('ana').get(f'/api/polls/{pid}').json.get('your_score') or {}
    check('Ana, who skipped two, scores her one pick', ana.get('correct') == 1, str(ana))
    return pid


def scene_scout(bot, chan):
    say("\n▶ I. Scouting: Cam turns roasts off; Ana scouts in Discord")
    r = site('cam').put('/api/auth/profile', json={'roastable': False})
    check('Cam switches off "Fair game for challenge scouting" on the site', r.status_code == 200, r.json.get('error') if r.status_code != 200 else '')
    it = discord('ana')
    run(bot.challenge_scout.callback(it))
    view = it.last[2]['view']
    roasts = [i for i in ids(view) if (i or '').startswith('scout:roast:')]
    check('no 🔥 Roast for Cam', f'scout:roast:{U["cam"]}' not in roasts, str(roasts))
    r = site('ana').post(f'/api/challenges/scout/{U["cam"]}/roast', json={'group_id': G})
    check("and the site won't roast Cam either", r.status_code >= 400 or not (r.json or {}).get('roast'), str(r.json)[:80])


def scene_solo(bot, chan):
    say('\n▶ J. Solo games in Discord show on the site\'s game pages')
    from discord import app_commands
    it = discord('ana')
    run(bot.play_solo.callback(it, game=app_commands.Choice(name='Higher or lower', value='higher_lower')))
    rid = None
    from app import QuizRound
    with app.app_context():
        r = QuizRound.query.filter_by(user_id=U['ana'], kind='higher_lower', status='open').first()
        rid = r and r.id
    if rid:
        with app.app_context():
            chain = json.loads(db.session.get(QuizRound, rid).state_json)['chain']
        miss = 'after' if chain[-1]['year'] < chain[-2]['year'] else 'before'
        site('ana').post('/api/quizzes/answer', json={'group_id': G, 'round_id': rid, 'choice': miss})
    page = site('dee').get(f'/api/play/higher-lower?group_id={G}').json
    check("Ana's Discord run is on the club's board on the site", any(b['user']['id'] == U['ana'] for b in page['board']),
          str([(b['user']['name'], b['best']) for b in page['board']]))


def scene_records(bot, chan):
    say('\n▶ K. Records and the leaderboard count the same')
    import stakes
    lb = site('dee').get(f'/api/groups/{G}/leaderboard?period=all').json['rows']
    with app.app_context():
        nets = stakes.kernels_for(list(U.values()), G, None)
    mine = {r['user']['id']: r['breakdown']['challenges'] for r in lb if r['user']['id'] in U.values()}
    check("each member's challenge kernels on the leaderboard match their decided challenges and tournaments",
          all(mine[u] == nets.get(u, 0) for u in mine), str({NAMES[u]: (mine[u], nets.get(u, 0)) for u in mine}))


def scene_modes(bot, chan):
    say('\n▶ L. Every solo game in Discord on the full data: a trivia level, a decade, and the rest')
    from discord import app_commands
    from app import QuizRound, TriviaQuestion
    solo = lambda game, **kw: run(bot.play_solo.callback(it := discord('ben'), game=app_commands.Choice(name=game, value=game), **kw)) or it
    it = solo('trivia')                                        # today's question first, if Ben hasn't had it
    view = it.last[2].get('view') if len(it.last) > 2 else None
    first = [i for i in ids(view) if (i or '').startswith('trivia:') and not i.startswith('trivia:more')]
    if first:
        press(bot.TriviaButton, first[0], discord('ben'))
    it = press(bot.TriviaMoreButton, 'trivia:more:hard', discord('ben'))
    with app.app_context():
        q = TriviaQuestion.query.filter(TriviaQuestion.asked_by == U['ben']).order_by(TriviaQuestion.id.desc()).first()
    check('🎲 Another one, Hard: a hard anytime question (or the closest)', q and q.difficulty in ('hard', 'medium'),
          f"{q and q.difficulty}: {q and q.prompt[:60]}")
    decades = run(bot.decade_autocomplete(discord('ben'), ''))
    check('decade: suggests the club\'s decades', decades, ', '.join(c.name for c in decades))
    pick = next((c for c in decades if c.value == '1970'), decades[0])
    it = solo('higher_lower', decade=pick.value)
    with app.app_context():
        r = QuizRound.query.filter_by(user_id=U['ben'], kind='higher_lower', status='open').first()
        chain = json.loads(r.state_json)['chain'] if r else []
    d = int(pick.value)
    check(f'Higher or lower in {pick.name}: every film from it', chain and all(d <= f['year'] < d + 10 for f in chain),
          ', '.join(f"{f['title']} ({f['year']})" for f in chain))
    for game in ('who_said', *(('still', 'reviews') if TMDB else ())):
        it = solo(game)
        kw = it.last[2] if len(it.last) > 2 else {}
        e = kw.get('embed')
        check(f'{game}: a round to play', e and kw.get('view') and len(ids(kw['view'])) >= 4,
              (e.description or '')[:70].replace('\n', ' ') if e else (it.last[1] or '')[:70])
    r = site('ana').post('/api/challenges', json={'group_id': G, 'visibility': 'club', 'kind': 'gauntlet', 'games': 5,
                                                  'rounds': [{'kind': k, 'questions': 2} for k in ('who_said', 'higher_lower', 'still', 'reviews', 'emoji')],
                                                  'opponents': [U['ben']], 'stake': 0, 'deadline': 'tonight'})
    check('a gauntlet of all five quiz games can be made', r.status_code == 201, r.json.get('error'))


SCENES = {'A': scene_cross, 'B': scene_discord_start, 'C': scene_tie, 'D': scene_forfeit, 'E': scene_refund,
          'F': scene_tournament, 'G': scene_short_tournament, 'H': scene_poll, 'I': scene_scout, 'J': scene_solo,
          'K': scene_records, 'L': scene_modes}

if __name__ == '__main__':
    bot, chan = setup()
    for key in (sys.argv[1:] or list(SCENES)):
        try:
            SCENES[key](bot, chan)
        except Exception:
            results.append((f'scene {key} crashed', False))
            say('  ✗ crashed:\n' + traceback.format_exc())
    bad = [w for w, ok in results if not ok]
    say(f"\n{len(results) - len(bad)} of {len(results)} checks passed" + (f"; failed: {bad}" if bad else ''))
    say(f'#movies got {sum(1 for x in chan.log if x[0] == "send")} posts and {sum(1 for x in chan.log if x[0] == "edit")} edits '
        '(a fake channel; nothing reached Discord)')
