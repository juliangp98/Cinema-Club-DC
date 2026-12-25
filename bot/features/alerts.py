"""What the bot tells people: new showtimes as they're booked, the Monday digest (both the
club's to choose: /club, Club settings), "did you go?" after a screening, and members' alerts
by DM (theirs to change under /profile, Alerts).
"""

import re
from datetime import datetime, time as dtime, timezone
import discord
from discord.ext import tasks
import club_embeds
import embeds
import people_embeds
import wording
from api import ApiError
from .shared import (DEFAULT_GROUP_ID, DIGEST_OFF_MSG, GONE_MSG, PUBLIC, SITE_URL, _unmarked, api, channel_for, client, club, club_now,
                     connected_clubs, discord_identity, dm_owner, known_as, marked, register, reply_failure, send_once, use_club, zone_now)
from . import challenges, club as club_screens, games, menu, play, posting, threads, tournaments      # used at call time, so the order they load in doesn't matter


# ─── Announce loop ────────────────────────────────────────────────────────────

@tasks.loop(seconds=60)
async def announce_loop():
    clubs = [g for g, _ in connected_clubs()]
    if not clubs:
        return
    try:
        events = await api.get('/api/internal/scrape-events', unannounced=1)
    except Exception as e:
        print(f'announce_loop: fetch failed: {e}')
        return

    # Theatre drops are announced only in the servers of clubs that turned that
    # theatre on (Club settings, here or on the site: fail closed, they're
    # opt-in). Every theatre's new showtimes, and watchlist tags, reach people
    # through the Monday digest regardless.
    enabled = {}
    for gid in clubs:
        try:
            enabled[gid] = set((await api.get('/api/internal/alerts', group_id=gid)).get('slugs', []))
        except Exception as e:
            print(f'announce_loop: alerts fetch for club {gid} failed: {e}')
            enabled[gid] = set()

    for event in events:
        key, again, up = ('event', event.get('id')), False, []
        try:
            if event['event_type'] in ('new_drop', 'new_showtimes'):
                slug = (event.get('payload') or {}).get('theatre_slug')
                for gid in clubs:
                    channel = channel_for(gid)
                    if channel is None or slug not in enabled[gid]:
                        continue
                    try:
                        msg = await send_once((*key, gid), lambda: channel.send(embed=embeds.drop_embed(event), nonce=known_as(*key, gid)))
                        up.append({'group_id': gid, 'channel_id': str(channel.id), 'message_id': str(getattr(msg, 'id', '') or '')})
                    except Exception as e:    # one club's channel can't stop the others', or have theirs posted again
                        print(f"announce_loop: event {event.get('id')} for club {gid} failed: {e}")
                        again = again or not (isinstance(e, discord.HTTPException) and 400 <= e.status < 500)      # (a no from Discord is still one in a minute)
            elif event['event_type'] == 'scrape_error':
                await send_once(key, lambda: dm_owner(embeds.error_embed(event)))   # not channel news
            if again:                         # Discord's own trouble: that club's next time (the rest have theirs)
                continue
            await api.post(f"/api/internal/scrape-events/{event['id']}/announced", {'up': up})
            marked(key, *((*key, gid) for gid in clubs))
        except Exception as e:
            print(f"announce_loop: failed for event {event.get('id')}: {e}")

    # Notes for the owner: the AI changed models, a key works.
    try:
        activity = await api.get('/api/internal/activity-events', unannounced=1)
    except Exception as e:
        print(f'announce_loop: activity fetch failed: {e}')
        activity = []

    for ev in activity:
        key = ('activity', ev.get('id'))
        try:
            if ev['kind'] in ('llm_switch', 'owner_note'):
                await send_once(key, lambda: dm_owner(embeds.owner_embed((ev.get('payload') or {}).get('message') or 'The AI models changed.',
                                                                         *(['The chatbot changed models'] if ev['kind'] == 'llm_switch' else []))))
            await api.post(f"/api/internal/activity-events/{ev['id']}/announced")
            marked(key)
        except Exception as e:
            print(f"announce_loop: activity failed for {ev.get('id')}: {e}")


@announce_loop.before_loop
async def before_announce():
    await client.wait_until_ready()


# ─── Weekly digest (Mondays 10:00, each club's city's time) ───────────────────
# Only for clubs that turned it on; the site publishes its copy (the Feed, the
# bell) at the same time. Club settings shows it either way. The loop wakes at
# the top of every hour; a club's digest goes out the hour its city reaches
# Monday 10:00 (US cities are whole hours apart). One that couldn't be posted
# then, or that nobody was up to post, goes out at the next hour that Monday it can.
DIGEST_OFF = 'off'
DIGEST_DAY, DIGEST_HOUR = 0, 10
_digest_owed = {}                 # club → the Monday its digest couldn't be posted
_digest_done = {}                 # …and the last one it was, by this process


@tasks.loop(time=[dtime(hour=h, minute=0, tzinfo=timezone.utc) for h in range(24)])
async def digest_loop():
    for gid, _ in connected_clubs():      # each club's own digest, in its own server, on its own clock
        now = club_now(gid)
        if now.weekday() != DIGEST_DAY or now.hour < DIGEST_HOUR or _digest_done.get(gid) == now.date():
            continue
        use_club(gid)
        owed = _digest_owed.pop(gid, None) == now.date()
        known = {} if owed or now.hour == DIGEST_HOUR else {'unless_up': True}      # (started since: only the site knows if it went out)
        if await post_digest(channel_for(gid), tag_watchers=True, **known):
            _digest_done[gid] = now.date()
        else:
            _digest_owed[gid] = now.date()


@digest_loop.before_loop
async def before_digest():
    await client.wait_until_ready()


async def post_digest(channel, tag_watchers=False, unless_up=False):
    """Post the current club's weekly digest to `channel`; returns True on
    success, DIGEST_OFF when the club has it off (Club settings).
    Only the scheduled Monday post tags watchlist owners, and the tags are
    recorded so nobody is re-tagged about the same film for two weeks (as is
    its first line, so the next one says something else). `unless_up`: nothing, if this week's is there already."""
    if channel is None:
        return False
    try:
        digest, said, line = await _digest(PUBLIC)
        if not digest.get('enabled'):
            return DIGEST_OFF
        if unless_up and digest.get('posted'):
            return True
        content, embed, tagged, plans = embeds.digest_message(digest, tag_watchers=tag_watchers, line=line)
        msg = await channel.send(content, embed=embed, view=threads.digest_view(plans), nonce=known_as('digest', club(), content) if tag_watchers else None,
                           allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False))
    except Exception as e:
        print(f'digest failed: {e}')
        return False
    await _delivered(said, tagged, {'message_id': str(msg.id), 'channel_id': str(channel.id)} if getattr(msg, 'id', None) else {})
    return True


async def _delivered(said, tagged=(), where=None):
    """`where`: Monday's own, for "Last one" in Club settings."""
    try:
        await api.post('/api/internal/digest/delivered', {'watchlist_ids': list(tagged), 'group_id': club(), 'line': said, **(where or {})})
    except Exception as e:
        print(f'digest: recording what it said (and who it tagged) failed: {e}')


# ─── "Did you go?" (attendance) ───────────────────────────────────────────────
# After a screening someone RSVP'd going to, the bot asks by DM — privately,
# daytime only, at most once a day (the backend enforces the daily cap and never
# re-asks about a screening). Buttons survive bot restarts: their custom ids
# carry the answer + screening, and DynamicItem rebuilds them on any click.

ATTENDANCE_ID_RE = re.compile(r'att:(?P<status>went|missed):(?P<sid>[0-9]+)')
_dm_fallback = {}   # discord id -> {screenings, tz}, for people whose DMs are closed


class AttendanceButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r'att:(?P<status>went|missed):(?P<sid>[0-9]+)'):
    def __init__(self, status, showtime_id, label=None, row=None):
        super().__init__(discord.ui.Button(
            label=label or ('Went' if status == 'went' else "Didn't go"),
            style=discord.ButtonStyle.success if status == 'went' else discord.ButtonStyle.secondary,
            custom_id=f'att:{status}:{showtime_id}', row=row))
        self.status, self.showtime_id = status, showtime_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match['status'], int(match['sid']))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            result = await api.post('/api/internal/attendance', {
                **discord_identity(interaction), 'showtime_id': self.showtime_id, 'status': self.status})
        except Exception as e:
            await reply_failure(interaction, e, 'attendance answer', "Couldn't save that ({status}).", GONE_MSG)
            return
        await interaction.edit_original_response(
            view=answered_view(interaction.message, self.showtime_id, self.status, result))
        if self.status == 'went':
            await interaction.followup.send(
                f"Logged **{embeds.plain(result['title'])}** to your stubs. Got a take? Tap **Discuss** to "
                f"comment (it opens the screening's thread), or add it on the site: "
                f"{SITE_URL}/calendar?showtime={self.showtime_id}", view=threads.discuss_view(self.showtime_id), ephemeral=True)


def _when_short(iso):
    return datetime.fromisoformat(iso).strftime('%a %-m/%-d')


def attendance_embed(screenings, tz=None, posters=None):
    """"Did you make it to Psycho last night?" (`tz`: their clock's), or a list if there are more, with the posters."""
    diary = lambda s: " It's in your Letterboxd diary." if s.get('letterboxd') else ''
    where = lambda s, *when: ', '.join(x for x in (*when, embeds.plain(s['theatre']), s.get('format_label')) if x)
    one = screenings[0]
    if len(screenings) == 1:
        title = f"Did you make it to {embeds.plain(one['title'])} {wording.when_it_was(datetime.fromisoformat(one['start_time']), zone_now(tz))}?"
        embed = discord.Embed(title=embeds._short(title), description=f'{where(one)}.{diary(one)}', colour=embeds.at_theatre(one.get('theatre_color')),
                              url=f"{SITE_URL}/calendar?showtime={one['showtime_id']}")
        return embeds.with_posters(embed, {'poster_url': one.get('poster_url')})
    return embeds.with_posters(discord.Embed(title='Did you make it to these?', colour=embeds.AMBER, description='\n'.join(
        f"**{embeds.plain(s['title'])}**, {where(s, _when_short(s['start_time']))}{f'.{diary(s)}' if diary(s) else ''}" for s in screenings)), posters)


def attendance_view(screenings):
    view = discord.ui.View(timeout=None)
    for row, s in enumerate(screenings[:5]):   # one row per screening; Discord allows 5
        suffix = f" ({_when_short(s['start_time'])})"                 # (one by itself: the card above says which)
        label = 'Went' if len(screenings) == 1 else f"Went · {s['title']}"[:80 - len(suffix)] + suffix
        view.add_item(AttendanceButton('went', s['showtime_id'], label=label, row=row))
        view.add_item(AttendanceButton('missed', s['showtime_id'], row=row))
    return menu.my_alerts(view, 'attendance', row=min(len(screenings), 4))


def answered_view(message, showtime_id, status, result):
    """The prompt's buttons with the answered screening replaced by its answer."""
    view = discord.ui.View(timeout=None)
    for row, action_row in enumerate(message.components if message else []):
        for comp in getattr(action_row, 'children', []):
            match = ATTENDANCE_ID_RE.fullmatch(comp.custom_id or '')
            if match and int(match['sid']) == showtime_id:
                if match['status'] == 'went':      # one result button where the pair was
                    mark = 'Went' if status == 'went' else "Didn't go"
                    view.add_item(discord.ui.Button(label=f"{mark} · {result['title']}"[:80], disabled=True,
                                                    style=comp.style, row=row))
            elif match:
                view.add_item(AttendanceButton(match['status'], int(match['sid']), label=comp.label, row=row))
            elif known := re.fullmatch(r'm(o?):\d*:(.+)', comp.custom_id or ''):       # Stop these DMs, My alerts
                again = menu.MenuButton(known[2], label=comp.label, style=comp.style, row=row)
                view.add_item(menu.apart(again) if known[1] else again)
            elif getattr(comp, 'url', None):       # a link (e.g. your stubs on the site)
                view.add_item(discord.ui.Button(label=comp.label, url=comp.url, row=row))
            else:                                  # an earlier answer — keep it as is
                view.add_item(discord.ui.Button(label=comp.label, style=comp.style, disabled=True, row=row))
    return view


ASK_HOURS = (10, 21)                       # "did you go?" DMs: daytime, the member's own clock
ALERT_HOURS = (8, 23)                      # alert DMs: likewise; nights wait for the morning


def awake(person, hours):
    return hours[0] <= zone_now(person.get('tz')).hour < hours[1]


@tasks.loop(minutes=30)
async def attendance_loop():
    try:
        prompts = await api.get('/api/internal/attendance/prompts')
    except Exception as e:
        print(f'attendance_loop: fetch failed: {e}')
        return
    for p in prompts:
        if not awake(p, ASK_HOURS):               # no DMs at night (theirs)
            continue
        uid = p['discord_user_id']
        asked = {('asked', uid, s['showtime_id']): s for s in p['screenings']}
        new = [s for key, s in asked.items() if key not in _unmarked]
        try:
            user = await client.fetch_user(int(uid))
            if new:
                await user.send(embed=attendance_embed(new, p.get('tz'), p.get('posters') if len(new) == len(asked) else None), view=attendance_view(new))
                _unmarked.update(dict.fromkeys(asked, True))
        except discord.Forbidden:
            _dm_fallback[uid] = p   # DMs closed: ask on their next command
        except Exception as e:
            print(f'attendance_loop: DM to {uid} failed: {e}')
            continue                              # try again next run
        try:
            await api.post('/api/internal/attendance/prompted', {
                'discord_user_id': uid, 'showtime_ids': [s['showtime_id'] for s in p['screenings']]})
            marked(*asked)
        except Exception as e:
            print(f'attendance_loop: marking prompted failed: {e}')


@attendance_loop.before_loop
async def before_attendance():
    await client.wait_until_ready()


# ─── Your alerts by DM (R8) ───────────────────────────────────────────────────
# A film on your watchlist got showings, tickets went on sale…: the site
# bundles each person's news per scrape run; this sends it. Nights wait for
# the morning. DMs closed: the alert is still in the site's bell.

@tasks.loop(seconds=60)
async def notify_loop():
    try:
        pending = await api.get('/api/internal/notifications/dm')
    except Exception as e:
        print(f'notify_loop: fetch failed: {e}')
        return
    for p in pending:
        if not awake(p, ALERT_HOURS):
            continue
        told = [i['id'] for i in p['items']]
        try:
            user = await client.fetch_user(int(p['discord_user_id']))
            told = await _tell(user, p)
        except discord.Forbidden:
            pass                                   # DMs closed: the bell has it
        except Exception as e:
            print(f"notify_loop: DM to {p['discord_user_id']} failed: {e}")
            continue                               # try again next run (only what didn't go out)
        try:
            if told:
                await api.post('/api/internal/notifications/dm-sent', {'ids': told})
                marked(*(('alert', i) for i in told))
        except Exception as e:
            print(f'notify_loop: marking sent failed: {e}')


# Alerts that are a card of their own (notify._card says which, and what about): the thing itself, with what there is to do about it.
CARDS = {'game_review': lambda *a: games.send_review(*a), 'challenge_invite': lambda *a: challenges.send_invite(*a),
         'tournament_invite': lambda *a: tournaments.send_tournament_invite(*a), 'tournament_match': lambda *a: challenges.send_match(*a),
         'bingo_win': lambda *a: play.dm_bingo_win(*a), 'bingo_card': lambda *a: play.dm_bingo_card(*a),
         'trivia_daily': lambda *a: play.dm_question(*a), 'trivia_result': lambda *a: play.dm_answer(*a), 'digest': lambda *a: dm_digest(*a)}


async def _tell(user, p):
    """Everything new for one person: the cards, one at a time, and the rest in one message. The ids that are done with:
    sent, or not theirs to answer any more (whoever sends a card looks first). One that fails is tried again next run,
    and doesn't hold up the others."""
    done, words = [], []
    for item in p['items']:
        what, *about = item['card'] or [None]
        if ('alert', item['id']) in _unmarked:
            done.append(item['id'])
        elif what not in CARDS:
            words.append(item)
        else:
            try:
                await send_once(('alert', item['id']), lambda: CARDS[what](user, p['discord_user_id'], *about))
                done.append(item['id'])
            except discord.Forbidden:
                raise
            except ApiError as e:
                if e.status in (400, 403, 404):                        # it's gone since, or they've left
                    done.append(item['id'])
                print(f"notify_loop: {what} {about}: {e}")
            except Exception as e:
                print(f"notify_loop: {what} {about} to {p['discord_user_id']}: {e!r}")
    if words:
        every = len(words) == sum(not i['card'] for i in p['items'])
        kinds = {i['about']: i['about_name'] for i in words}
        await menu.dm(user, None, embeds.alerts_embed(words, *((p['title'], p['sheet']) if every else ())), lambda: film_rows(words),
                      next(iter(kinds)) if len(kinds) == 1 else [(name, k) for k, name in kinds.items()])
        ids = [i['id'] for i in words]
        _unmarked.update({('alert', i): True for i in ids})
        done += ids
    return done


def film_rows(items):
    """Under alerts about films: when it's playing, off the watchlist, and an end to the search it fits. Several: lists to pick one from."""
    look = [[menu.MenuButton(menu.to('to-check'), club_id=DEFAULT_GROUP_ID, label='Have a look', style=discord.ButtonStyle.primary)]] if any(
        i['kind'] == 'answer_ask' for i in items) else []
    films = {i['movie_id']: i['title'] for i in items if i['movie_id'] and i['title']}
    kept = {i['movie_id']: i['title'] for i in items if i['movie_id'] in films and i['watching']}
    searches = {i['search']['id']: i['search']['label'] for i in items if i['search']}
    if len(films) > 1:
        return [*look, menu.pick('See when one is playing', [(title, mid) for mid, title in list(films.items())[:25]], menu.to('film', f=menu.PICK)),
                *([menu.apart(menu.pick('Take one off my watchlist', [(title, mid) for mid, title in list(kept.items())[:25]], menu.to('want', f=menu.PICK, off='1')))]
                  if kept else []),
                *([menu.apart(menu.pick('Stop a saved search', [(label, sid) for sid, label in list(searches.items())[:25]], menu.to('al-stop', x=menu.PICK)))]
                  if searches else [])]
    return [*look, [*(menu.button("When it's playing", menu.to('film', f=mid), 'main') for mid in films),
             *(menu.apart(menu.button('Off my watchlist', menu.to('want', f=mid, off='1'))) for mid in kept),
             *(menu.apart(menu.button('Stop this search', menu.to('al-stop', x=sid))) for sid in list(searches)[:1])]]


async def dm_digest(user, uid, group_id):
    """The Monday digest, for whoever asked for it by DM too: the same as the channel's, and nobody's tagged."""
    use_club(group_id)
    digest, _, line = await _digest({'discord_user_id': uid})
    if digest.get('enabled'):
        _, embed, _, plans = embeds.digest_message(digest, line=line)
        await menu.dm(user, group_id, embed, lambda: threads.digest_rows(plans), 'digest')


@notify_loop.before_loop
async def before_notify():
    await client.wait_until_ready()


WHERE_ALERTS = 'Change this any time in `/profile`, under Alerts.'
ASK_ALERTS = ('Want to hear when a theatre books (or announces) films on your watchlist? '
              'Nothing is sent unless you choose. Every alert also shows in the bell on the site.')
ASK_SEARCH = ('Want a DM when a theatre books a film that fits your saved searches (or one on your watchlist)? '
              'Nothing is sent unless you choose. Every alert also shows in the bell on the site.')
ASK_ATTENDANCE = ('Want a DM after screenings you\'re going to, to log whether you made it? '
                  'It keeps your stubs (and kernels) right. Nothing is sent unless you choose.')


# Each yes: its button, what it saves, and what's said about it.
YES = {'dm': ('DM me', {'channels': {'discord': True}}, "I'll DM you when there's news about your films."),
       'digest': ('Mention me in the Monday digest', {'digest_mentions': True}, 'The Monday digest will mention you when a film on your watchlist is in it.'),
       'went': ('Yes, DM me', {'types': {'attendance': True}}, "I'll ask you the day after."),
       'no': ('No thanks', None, 'Got it.')}


async def ask(interaction, words, *keys):
    """The one-time "how should we tell you?" (opt-in notifications): a button for each yes, and "No thanks". Only they see it. It's asked
    once, so its buttons are a menu's, which go on working however long it's left."""
    await interaction.followup.send(words, ephemeral=True, view=menu.view_of([_yeses(keys)]))


def _yeses(keys):
    return [*(menu.button(YES[k][0], menu.to('al-yes', k=k, more='.'.join(x for x in keys if x != k)), 'yes') for k in keys),
            menu.button(YES['no'][0], menu.to('al-yes', k='no'))]


@menu.action('al-yes', anywhere=True)
async def said_yes(m, k='', more=''):
    """One of those; whatever else was asked with it is still there to say yes to."""
    _, change, words = YES.get(k) or YES['no']
    if change:
        await api.post(SETTINGS, {**m.who, **change})
    left = [x for x in more.split('.') if change and x in YES]
    return menu.Card(None, [_yeses(left) if left else [], [menu.button('My alerts', menu.to('alerts'))]], text=f'{words} {WHERE_ALERTS}', post=False)


async def ask_after_watch(interaction, result):
    """First watchlist add: ask how (if at all) to hear about watchlist news."""
    if result.get('alert_prompt'):
        await ask(interaction, ASK_ALERTS, 'dm', *(['digest'] if result.get('digest_choice') == 'ask' else []))


async def ask_after_going(interaction, result):
    """First "Going": ask about "Did you make it?" DMs."""
    if result.get('attendance_prompt'):
        await ask(interaction, ASK_ATTENDANCE, 'went')


# ─── Your alerts ──────────────────────────────────────────────────────────────
# Under /profile. Never posted. Everything's off until somebody turns it on.

SETTINGS = '/api/internal/notifications/settings'


@menu.screen('alerts', parent='profile', anywhere=True)
async def your_alerts(m):
    """Where they reach you, which you get, how you hear about the digest, and the saved searches: Settings, Alerts on the site.
    (What of yours goes in the channel is under Privacy: profile.py.)"""
    s = await api.post(SETTINGS, m.who)
    ways = [(label, key) for key, label in people_embeds.CHANNELS if s['available'].get(key)]
    which, searches = people_embeds.alert_kinds(s), s.get('searches') or []
    return menu.Card(people_embeds.alert_settings_embed(s), [
        ways and menu.pick('Where: tick any', ways, menu.to('al-where'), chosen=[k for _, k in ways if s['channels'][k]], least=0, most=len(ways)),
        menu.pick('Which: tick any', [(label, key, about) for key, label, about, _ in which], menu.to('al-which'),
                  chosen=[key for key, _, _, on in which if on], least=0, most=len(which)),
        menu.pick('The Monday digest', [(f'The Monday digest: {name}', key, about) for key, name, about in people_embeds.DIGEST], menu.to('al-digest', v=menu.PICK), chosen=s['digest']),
        _to_stop_or_not(searches, s['stopped'])],
        site=('On the site', f'{SITE_URL}/me?tab=settings&page=alerts'))


def _to_stop_or_not(searches, stopped):
    """One list for both, since there's room for one: the saved searches to stop, and the DMs they stopped, to get again."""
    again = [(f"DM me again: {x['label']}", f"@{menu.to('dm-stop', k=x['key'], on='1')}") for x in stopped]
    says = 'Stop a saved search' if not again else 'Stop a search, or get DMs again' if searches else 'Get DMs again'
    return (searches or again) and menu.pick(says, [*again, *((f"Stop: {x['label']}" if again else x['label'], x['id']) for x in searches)][:25],
                                             menu.to('al-stop', x=menu.PICK))


@menu.action('dm-stop', anywhere=True)
async def stop_dms(m, k='', on=''):
    """"Stop these DMs", on every one the bot sends, and the way back."""
    await api.post(SETTINGS, {**m.who, 'dms': {k: bool(on)}})
    return menu.to('dms', k=k)


@menu.screen('dms', parent='alerts', anywhere=True)
async def one_kind(m, k=''):
    """One kind of DM: whether they get it, and the other way."""
    s = await api.post(SETTINGS, m.who)
    said = people_embeds.dms_embed(s, k)
    if not said:
        return menu.to('alerts')
    embed, off = said
    return menu.Card(embed, [[menu.button('Send them again' if off else 'Stop these DMs', menu.to('dm-stop', k=k, on='1' if off else '')),
                              menu.button('My alerts', menu.to('alerts'))]])


async def _change(m, **what):
    await api.post(SETTINGS, {**m.who, **what})
    m.say('Saved.')
    return menu.to('alerts')


@menu.action('al-where', anywhere=True)
async def alerts_where(m):
    there = (await api.post(SETTINGS, m.who))['available']
    return await _change(m, channels={key: key in m.picked for key, _ in people_embeds.CHANNELS if there.get(key)})


@menu.action('al-which', anywhere=True)
async def alerts_which(m):
    """The types, and two that are kept elsewhere: a Letterboxd watchlist's films, and the DM about a file in a channel."""
    kinds = {key for key, *_ in people_embeds.alert_kinds(await api.post(SETTINGS, m.who))}
    more = {**({'letterboxd_alerts': 'letterboxd' in m.picked} if 'letterboxd' in kinds else {}), **({'zips_quiet': 'zips' not in m.picked} if 'zips' in kinds else {})}
    return await _change(m, types={k: k in m.picked for k in kinds - {'letterboxd', 'zips'}}, **more)


@menu.action('al-digest', anywhere=True)
async def alerts_digest(m, v=''):
    return await _change(m, digest=v)


@menu.action('al-stop', anywhere=True)
async def alerts_stop(m, x=''):
    return await _change(m, remove_search=int(x))


@client.event
async def on_app_command_completion(interaction: discord.Interaction, command):
    await ask_waiting(interaction)


async def ask_waiting(interaction):
    """Members with DMs closed get the "did you go?" prompt privately after
    their next command, or their next press in a menu, instead."""
    ask = _dm_fallback.pop(str(interaction.user.id), None)
    if not ask:
        return
    try:
        await interaction.followup.send(embed=attendance_embed(ask['screenings'], ask.get('tz'), ask.get('posters')), view=attendance_view(ask['screenings']),
                                        ephemeral=True)
    except Exception as e:                        # e.g. the command answered with a form
        _dm_fallback[str(interaction.user.id)] = ask
        print(f'attendance fallback prompt failed: {e}')


# ─── What the bot posts: new showtimes, and the Monday digest ─────────────────

@menu.screen('new-shows', parent='club-settings')
async def new_showtimes(m):
    """Had a screen of its own once, and buttons on old messages still come here: it's a list in What the bot posts."""
    return menu.to('bot-posts')


LISTED = 25                      # what a list holds: a club that follows more has the rest on the site


def showtimes_list(s):
    """Which theatres' new showtimes go up as they're booked."""
    listed = s['theatres'][:LISTED]
    on = [t['slug'] for t in listed if t['on']]
    return listed and menu.pick('New showtimes: tick any theatre', [(t['name'], t['slug']) for t in listed], menu.to('new-shows-on'), chosen=on, least=0, most=len(listed))


@menu.action('new-shows-on')
async def new_showtimes_on(m):
    beyond = [t['slug'] for t in (await club_screens.club_choices(m))['theatres'][LISTED:] if t['on']]
    await club_screens.choose_for_club(m, theatres=[*m.picked, *beyond])
    return menu.to('bot-posts')


async def _digest(asker):
    """This week's: (what the backend says, which line it opens with, the line)."""
    digest = await api.get('/api/internal/digest', **{'group_id': club(), **asker}, days=7)
    return digest, *wording.digest(digest, digest.get('said'))


async def _may_post(m):
    s = await club_screens.club_choices(m)
    if not s['may']:
        raise menu.Sorry(club_embeds.ORGANIZERS)


@menu.screen('digest', parent='bot-posts', slow=True)
async def the_digest(m):
    """This week's, as it would go up. The posted one is its own message, with its Going buttons."""
    await _may_post(m)
    digest, _, line = await _digest(m.who)
    _, embed, _, plans = embeds.digest_message(digest, line=line)
    up, on = posting.is_up(m.interaction, 'digest'), digest.get('enabled')
    return menu.Card(embed, [
        threads.plans_row(plans), threads.on_the_site(),
        [menu.link('See it', up.url), menu.MenuTakeDown(up.channel_id, up.message_id)] if up and up.by == m.interaction.user.id
        else [menu.button(posting.label(m.interaction), menu.to('digest-post'))] if on else [menu.button('What the bot posts', menu.to('bot-posts'))]],
        text=None if on else DIGEST_OFF_MSG)


@menu.action('digest-post')
async def digest_post(m):
    """Up it goes, where they are. It tags nobody (only Monday's own does)."""
    await _may_post(m)
    digest, said, line = await _digest(m.who)
    if not digest.get('enabled'):
        raise menu.Sorry(DIGEST_OFF_MSG)
    _, embed, _, plans = embeds.digest_message(digest, line=line)
    m.say(await menu.put_up(m.interaction, 'digest', {'embed': embed, 'view': threads.digest_view(plans)},
                            lambda: _delivered(said)))


register(items=(AttendanceButton,), loops=(announce_loop, digest_loop, attendance_loop, notify_loop,))
