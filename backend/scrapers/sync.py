"""DB persistence for scraped movies + showtimes, with change detection.

sync_to_db() upserts one theatre's scrape results and records a ScrapeRun.
When a scrape adds a burst of new showtimes (a venue "dropping" its next
month of programming) it emits a ScrapeEvent that the Discord bot announces.
"""

import datetime
import json
import re

import places

from .base import (event_label, extract_format_label, nice_title, normalize_title,
                   parse_movie_title, show_end, title_search_variants)

# A film with no TMDB match is looked up again at most this often. Titles that
# never match (shorts programs, trivia nights) would otherwise cost API calls on
# every scrape of every venue.
ENRICH_RETRY_AFTER = datetime.timedelta(days=7)


def enrichment_due(movie, force=False):
    if movie.tmdb_id or movie.year_until:                    # (one TMDB dropped is for film_facts._find_again to look for)
        return False
    return (force or not movie.enrich_attempted_at
            or datetime.datetime.utcnow() - movie.enrich_attempted_at >= ENRICH_RETRY_AFTER)


def lookup_film(enrich_movie, label, scraped_year=None):
    """Enrich a venue label. Searches each title variant (full clean title
    first), preferring a year written in the label over the scraped one, which
    is often a re-release date ('HIS GIRL FRIDAY (1940)' listed as 2026)."""
    _, title_year = parse_movie_title(label)
    variants = title_search_variants(label)
    return enrich_movie(variants[0], title_year or scraped_year or None, alternates=variants[1:])


def adopt_matched_title(movie, enriched, label):
    """A film titled from a program billing ("Count Gore De Vol presents THE
    FLY") that TMDB identified through the stripped title takes that title;
    the billing lives on as its screenings' event label. Only applies when the
    film was titled from this very label, so a film's established title never
    flips between venues. Returns the old title when renamed, else None."""
    query = (enriched or {}).get('matched_query')
    own = normalize_title(label)
    if query and normalize_title(movie.title) == own and normalize_title(query) != own:
        old, movie.title = movie.title, nice_title(query, enriched.get('tmdb_title'))[:200]
        return old
    return None


def remembered(enrich_movie):
    """enrich_movie, answering a question it was already asked from memory."""
    seen = {}

    def lookup(title, year=None, alternates=()):
        key = (title, year, tuple(alternates or ()))
        if key not in seen:
            seen[key] = enrich_movie(title, year, alternates=alternates)
        return seen[key]
    return lookup


def look_up_first(db, Movie, MovieAlias, items, enrich_movie):
    """Every film's TMDB / OMDb lookup, before anything is written: a write
    holds SQLite's lock until the commit, and the site and the bot can't
    write meanwhile (an admin's Skip, an RSVP), so the network calls mustn't
    happen inside one. Returns enrich_movie remembering the answers."""
    lookup = remembered(enrich_movie)
    for m in items:
        if m.get('title'):
            _match_movie(Movie, MovieAlias, m, lookup)
    db.session.rollback()                        # end the read: the writes start on a fresh view
    return lookup


def other_film(movie, year):
    """Is a film from `year` with `movie`'s title another one? Where `movie`'s own year was TMDB's and had to go
    (tmdb_terms.forget), nothing says it's the same, so yes."""
    if not year:
        return False
    if movie.release_year:
        return str(movie.release_year) != str(year)
    return bool(movie.tmdb_id or movie.year_until)


def _match_movie(Movie, MovieAlias, m, enrich_movie):
    """Find the Movie for scraped dict `m`.

    Returns (movie_or_None, enriched_or_None, looked_up). Ladder: a venue label
    seen before → TMDB id → same clean title with an agreeing year. Known labels
    cost no API calls, apart from the weekly retry for films still unmatched.
    """
    label = m['title'].strip()[:255]
    alias = MovieAlias.query.filter_by(title=label).first()
    # (a film TMDB identified, or did once, is found below, by its id or its year: another "Nosferatu" may be the other one)
    movie = alias.movie if alias else Movie.query.filter_by(title=label, tmdb_id=None, year_until=None).first()
    if movie:
        if not enrichment_due(movie):
            return movie, None, False
        return movie, lookup_film(enrich_movie, label, m.get('release_year') or movie.release_year), True

    enriched = lookup_film(enrich_movie, label, m.get('release_year'))
    if enriched:
        movie = Movie.query.filter_by(tmdb_id=enriched['tmdb_id']).first()
        if movie:
            return movie, enriched, True

    _, title_year = parse_movie_title(label)
    year = str((enriched or {}).get('release_year') or title_year or m.get('release_year') or '')
    for cand in Movie.query.filter_by(title_normalized=normalize_title(label)).all():
        # Same clean title; require year agreement when both sides have one
        if other_film(cand, year):
            continue
        # (a title and a year aren't enough to say TMDB has one it dropped again: film_facts._find_again is choosier)
        return cand, None if cand.year_until else enriched, True
    return None, enriched, True


def consolidate_catalog():
    """Idempotent catalog cleanup (run by backfill_enrichment.py):

      1. remember every film's current title as a venue label, so the renames
         below never make the scraper look a film up again;
      2. retitle films to their clean title ('LICORICE PIZZA in 70mm' →
         'LICORICE PIZZA');
      3. merge films that are the same TMDB film — or an unmatched film with the
         same clean title and an agreeing year as a matched one;
      4. label existing screenings with the format and billing of the venue
         title their film was created from.
    Returns counts of what changed."""
    from app import app, db, Movie, MovieAlias, Showtime
    from references import fill_gaps, merge_film, plainest

    with app.app_context():
        movies = Movie.query.order_by(Movie.id).all()
        raw_title = {mv.id: mv.title for mv in movies}
        origin = dict(db.session.query(Showtime.id, Showtime.movie_id).all())
        stats = {'retitled': 0, 'merged': 0, 'labelled': 0}

        aliases = MovieAlias.query.all()
        known, labelled = {a.title for a in aliases}, {a.movie_id for a in aliases}
        for mv in movies:
            clean = parse_movie_title(mv.title)[0]
            if mv.title not in known and (clean != mv.title or mv.id not in labelled):
                db.session.add(MovieAlias(title=mv.title[:255], movie_id=mv.id))
                known.add(mv.title)
            if clean != mv.title:
                mv.title = clean
                stats['retitled'] += 1
            mv.title_normalized = normalize_title(mv.title)
        db.session.flush()

        # Same TMDB film.
        by_tmdb, gone = {}, set()
        for mv in movies:
            if mv.tmdb_id:
                by_tmdb.setdefault(mv.tmdb_id, []).append(mv)
        for group in by_tmdb.values():
            keep = plainest(group)
            for dup in group:
                if dup is not keep:
                    gone.add(dup.id)
                    fill_gaps(keep, dup)
                    merge_film(keep, dup)
                    stats['merged'] += 1
        db.session.flush()

        # Unmatched film with the same clean title as exactly one matched film.
        matched = {}
        for mv in movies:
            if mv.tmdb_id and mv.id not in gone:
                matched.setdefault(mv.title_normalized, []).append(mv)
        for mv in movies:
            if mv.tmdb_id or mv.id in gone or mv.year_until:              # (one TMDB dropped is the owner's to join: film_facts.link)
                continue
            cands = [c for c in matched.get(mv.title_normalized, []) if not other_film(c, mv.release_year)]
            if len(cands) == 1:
                fill_gaps(cands[0], mv)
                gone.add(mv.id)
                merge_film(cands[0], mv)
                stats['merged'] += 1
        db.session.flush()

        final_title = {mv.id: mv.title for mv in movies if mv.id not in gone}
        for st in Showtime.query.filter(db.or_(Showtime.format_label.is_(None),
                                               Showtime.event_label.is_(None))).all():
            raw = raw_title.get(origin.get(st.id))
            if raw is None or st.movie_id not in final_title:
                continue
            fmt = st.format_label or extract_format_label(raw)
            billing = st.event_label or event_label(raw, final_title[st.movie_id])
            if (fmt, billing) != (st.format_label, st.event_label):
                st.format_label, st.event_label = fmt, billing
                stats['labelled'] += 1

        db.session.commit()
        return stats


def _credit(names):
    """Who a venue credits, unless it's a stand-in for nobody yet: "TBD" for a secret screening would be one person who made them all."""
    return '' if re.fullmatch(r'\W*(tb[acd]|to be (announced|determined)|various( directors| artists)?|unknown|n/?a|none)\W*', names or '', re.I) else names or ''


def _apply_movie_fields(movie, m, enriched):
    """Enriched API data takes priority; scraped data is fallback; existing DB value last."""
    import tmdb_terms
    before = tmdb_terms.before(movie)
    picture = lambda url: url if str(url or '').startswith(('http://', 'https://')) else ''     # some venues send a picture's number instead
    m, movie.poster_url = {**m, 'poster_url': picture(m.get('poster_url'))}, picture(movie.poster_url)
    for who in ('director', 'starring'):
        m[who] = _credit(m.get(who))
        if getattr(movie, who) and not _credit(getattr(movie, who)):              # (saved before this was checked)
            setattr(movie, who, '')
    told = m.get('runtime_minutes') if m.get('runtime_minutes') != 120 else None        # (the scrapers say 120 when a venue doesn't say)
    if enriched:
        movie.director = enriched.get('director') or m.get('director') or movie.director
        movie.release_year = enriched.get('release_year') or m.get('release_year') or movie.release_year
        movie.runtime_minutes = enriched.get('runtime_minutes') or told or movie.minutes          # (none: TMDB knows the film, and not how long it is)
        movie.starring = enriched.get('starring') or m.get('starring') or movie.starring
        movie.description = enriched.get('description') or m.get('description') or movie.description
        movie.trailer_link = enriched.get('trailer_link') or m.get('trailer_link') or movie.trailer_link
        movie.poster_url = enriched.get('poster_url') or m.get('poster_url') or movie.poster_url
        movie.genres = enriched.get('genres') or movie.genres or ''
        movie.tmdb_id = enriched.get('tmdb_id') or movie.tmdb_id
        movie.imdb_id = enriched.get('imdb_id') or movie.imdb_id
        movie.backdrop_url = enriched.get('backdrop_url') or movie.backdrop_url
        movie.tagline = enriched.get('tagline') or movie.tagline
        movie.vote_average = enriched.get('vote_average') or movie.vote_average
        movie.content_rating = enriched.get('content_rating') or movie.content_rating
        movie.cast_json = enriched.get('cast_json') or movie.cast_json
        movie.crew_json = enriched.get('crew_json') or movie.crew_json
        movie.awards = enriched.get('awards') or movie.awards
        movie.ratings_json = enriched.get('ratings_json') or movie.ratings_json
        movie.trailer_key = enriched.get('trailer_key') or movie.trailer_key
        movie.original_language = enriched.get('original_language') or movie.original_language
        if enriched.get('omdb_ok'):                     # TMDB and OMDb both answered
            movie.details_refreshed_at = datetime.datetime.utcnow()
        tmdb_terms.looked_up(movie, enriched, before)
    else:
        # Once TMDB has identified the film, scraped data only fills gaps —
        # otherwise every scrape would replace TMDB's details with the venue's
        # (e.g. a 1940 film's year becoming the 2026 re-release date). The year
        # of one it dropped is what it's found again by, so nothing fills that.
        def scraped(field, current):
            return (current or m.get(field)) if movie.tmdb_id or movie.year_until else (m.get(field) or current)
        movie.director = scraped('director', movie.director)
        if not movie.year_until:
            movie.release_year = scraped('release_year', movie.release_year)
        if movie.tmdb_id or movie.year_until:
            movie.runtime_minutes = movie.runtime_minutes or told
        else:
            movie.runtime_minutes = m.get('runtime_minutes') or movie.runtime_minutes or 120
        movie.starring = scraped('starring', movie.starring)
        movie.description = scraped('description', movie.description)
        movie.trailer_link = scraped('trailer_link', movie.trailer_link)
        movie.poster_url = scraped('poster_url', movie.poster_url)

    movie.title_normalized = normalize_title(movie.title)
    movie.last_updated = datetime.datetime.utcnow()


def _movie_for(db, Movie, MovieAlias, m, enrich_movie):
    """The Movie for scraped dict `m` — matched, or made (and enriched) —
    with the venue's label remembered. Returns (movie, is_new)."""
    label = m['title'].strip()[:255]
    movie, enriched, looked_up = _match_movie(Movie, MovieAlias, m, enrich_movie)
    is_new = movie is None
    if is_new:
        # Title a new film by the variant TMDB matched ("THE FLY", not
        # "Count Gore De Vol presents THE FLY"), else the clean label.
        title = (enriched or {}).get('matched_query') or parse_movie_title(label)[0]
        movie = Movie(title=nice_title(title, (enriched or {}).get('tmdb_title'))[:200])
        db.session.add(movie)
    if looked_up and not enriched:
        movie.enrich_attempted_at = datetime.datetime.utcnow()
    adopt_matched_title(movie, enriched, label)
    _apply_movie_fields(movie, m, enriched)
    db.session.flush()
    if is_new or enriched:                  # new, or newly identified: on someone's Letterboxd list?
        import letterboxd
        letterboxd.match_films([movie])
    if not MovieAlias.query.filter_by(title=label).first():
        db.session.add(MovieAlias(title=label, movie_id=movie.id))
    return movie, is_new


def service_ready(need):
    """Is the service theatres with needs=`need` depend on working (the last full run's check)?"""
    from app import db, BotSetting
    row = db.session.get(BotSetting, f'ready_{need}')
    return bool(row and row.value == '1')


def set_service_ready(need, ok):
    """Remember a service's check and show or hide the theatres that need it.
    Returns the check before this one (True, False, or None: never checked).
    When it starts working, the owner gets a DM saying so — they asked to be
    told rather than keep checking."""
    from app import app, db, ActivityEvent, BotSetting, Theatre
    from scrapers import THEATRE_REGISTRY
    with app.app_context():
        row = db.session.get(BotSetting, f'ready_{need}') or BotSetting(key=f'ready_{need}')
        before = {'1': True, '0': False}.get(row.value)
        row.value = '1' if ok else '0'
        db.session.add(row)
        configs = [c for c in THEATRE_REGISTRY if c.needs == need and c.enabled]
        if configs:
            Theatre.query.filter(Theatre.slug.in_([c.slug for c in configs])).update(
                {'is_active': bool(ok)}, synchronize_session=False)
        if ok and before is not True:
            names = ', '.join(c.name for c in configs)
            db.session.add(ActivityEvent(kind='owner_note', payload_json=json.dumps({'message': (
                f"✅ {SERVICE_NAMES.get(need, need)} accepted the API key: {len(configs)} theatres are on the site now "
                f"({names}). Their showtimes are coming in with this scrape.")})))
        db.session.commit()
        return before


SERVICE_NAMES = {'amc': 'AMC'}


def sync_announced(cfg, items):
    """Films the theatre has announced (`announced_for`: a date) whose
    showtimes aren't up yet: remember them so they can be shown and
    watchlisted, and tell watchers. Call after the theatre's sync_to_db, so
    films already on sale are known. Returns how many are newly announced."""
    from app import app, db, Theatre, Movie, MovieAlias, Showtime, Announcement
    from enrich import enrich_movie
    import notify
    with app.app_context():
        theatre = Theatre.query.filter_by(slug=cfg.slug).first()
        if not theatre:
            return 0
        now = places.now_at(theatre)        # its city's clock
        unknown = [m for m in items if m.get('title') and m.get('announced_for') and m['announced_for'] >= now.date()
                   and not (m.get('tmdb_id') and Movie.query.filter_by(tmdb_id=m['tmdb_id']).first())]
        enrich_movie = look_up_first(db, Movie, MovieAlias, unknown, enrich_movie)
        theatre = Theatre.query.filter_by(slug=cfg.slug).first()
        # A film is on sale here if it has an upcoming showtime, or a recent
        # one (sold out, off sale or already started all count) no more than
        # a week before the post's date — so it doesn't flip back to "Coming
        # soon" once its show has started, sold out, or dropped off the
        # venue's site. A post dated later than that is a return engagement.
        upcoming = {mid for (mid,) in db.session.query(Showtime.movie_id).filter(
            Showtime.theatre_id == theatre.id, Showtime.start_time > now, Showtime.is_cancelled.isnot(True)).distinct()}
        last_show = dict(db.session.query(Showtime.movie_id, db.func.max(Showtime.start_time)).filter(
            Showtime.theatre_id == theatre.id, Showtime.is_cancelled.isnot(True),
            Showtime.start_time >= now - datetime.timedelta(days=30)).group_by(Showtime.movie_id).all())
        fresh = []
        for m in items:
            day = m.get('announced_for')
            if not m.get('title') or not day or day < now.date():
                continue
            movie = Movie.query.filter_by(tmdb_id=m['tmdb_id']).first() if m.get('tmdb_id') else None
            if movie is None:
                movie, _ = _movie_for(db, Movie, MovieAlias, m, enrich_movie)
            a = Announcement.query.filter_by(theatre_id=theatre.id, movie_id=movie.id).first()
            shown = last_show.get(movie.id)
            if movie.id in upcoming or (shown and shown.date() >= day - datetime.timedelta(days=7)):
                if a and not a.on_sale_at:
                    a.on_sale_at = datetime.datetime.utcnow()       # its tickets came up: not "Coming soon"
                continue
            if a is None:
                a = Announcement(theatre_id=theatre.id, movie_id=movie.id, expected_on=day)
                db.session.add(a)
                fresh.append(a)
            elif a.on_sale_at:
                if day <= a.expected_on + datetime.timedelta(days=7):
                    continue                     # this run's post, already on sale
                a.on_sale_at, a.first_seen_at = None, datetime.datetime.utcnow()   # back again, later
                fresh.append(a)
            a.expected_on, a.url, a.last_seen_at = day, (m.get('url') or '')[:500], datetime.datetime.utcnow()
        db.session.flush()
        notify.alert_announced(theatre, fresh)
        db.session.commit()
        print(f"  {cfg.slug}: {len(fresh)} newly announced")
        return len(fresh)


def sync_to_db(cfg, scraped_movies):
    """Upsert scraped movies + showtimes for one theatre and emit change events.

    `cfg` is a TheatreConfig from the registry. Returns the ScrapeRun id, or
    None if the theatre isn't seeded yet.
    """
    from app import app, db, Theatre, Movie, MovieAlias, Showtime, ScrapeRun, ScrapeEvent
    from enrich import enrich_movie

    with app.app_context():
        theatre = Theatre.query.filter_by(slug=cfg.slug).first()
        if not theatre:
            print(f"  Theatre '{cfg.slug}' not found in DB. Run app.py first to seed theatres.")
            return None
        enrich_movie = look_up_first(db, Movie, MovieAlias, scraped_movies, enrich_movie)
        theatre = Theatre.query.filter_by(slug=cfg.slug).first()

        now = places.now_at(theatre)        # its city's clock
        run = ScrapeRun(theatre_id=theatre.id, started_at=datetime.datetime.utcnow(),
                        movies_found=len(scraped_movies))
        db.session.add(run)

        # Snapshot pre-sync future state for diffing
        prev_future = Showtime.query.filter(
            Showtime.theatre_id == theatre.id,
            Showtime.start_time > now,
        ).all()
        prev_pairs = {(s.movie_id, s.start_time) for s in prev_future}
        prev_max_date = max((s.start_time for s in prev_future), default=None)

        if not scraped_movies:
            run.status = 'empty'
            run.finished_at = datetime.datetime.utcnow()
            run.prev_max_date = prev_max_date
            run.new_max_date = prev_max_date
            db.session.commit()
            print(f"  {cfg.slug}: scrape returned no movies — skipping sync (nothing changed)")
            return run.id

        new_movie_count = 0
        new_showtimes = []          # newly inserted Showtime rows
        scraped_pairs = set()       # every (movie_id, start_time) seen this run
        seen_rows = {}              # …and its row, so a show listed twice is one show

        for m in scraped_movies:
            if not m.get('title'):
                continue

            label = m['title'].strip()[:255]
            movie, is_new = _movie_for(db, Movie, MovieAlias, m, enrich_movie)
            new_movie_count += is_new

            format_label = extract_format_label(label)
            billing = event_label(label, movie.title)
            for st in m.get('showtimes', []):
                start = st['start_time']
                sold_out = bool(st.get('is_sold_out', False))
                # A venue that doesn't give runtimes: end by the film's own
                end = st.get('end_time') or show_end(start, movie.runtime_minutes)
                key = (movie.id, start)
                if key in seen_rows:        # same film, same time, another screen
                    row = seen_rows[key]
                    row.is_sold_out = row.is_sold_out and sold_out     # open if any screen is
                    continue
                scraped_pairs.add(key)
                existing = Showtime.query.filter_by(
                    movie_id=movie.id,
                    theatre_id=theatre.id,
                    start_time=start
                ).first()
                if not existing:
                    showtime = Showtime(
                        movie_id=movie.id,
                        theatre_id=theatre.id,
                        start_time=start,
                        end_time=end,
                        purchase_link=st.get('purchase_link'),
                        is_sold_out=sold_out,
                        is_cancelled=bool(st.get('is_cancelled')),
                        format_label=format_label,
                        event_label=billing,
                    )
                    db.session.add(showtime)
                    new_showtimes.append(showtime)
                    seen_rows[key] = showtime
                else:
                    existing.is_sold_out = sold_out
                    existing.end_time = end
                    existing.purchase_link = st.get('purchase_link') or existing.purchase_link
                    existing.format_label = format_label
                    existing.event_label = billing
                    existing.is_cancelled = bool(st.get('is_cancelled'))
                    existing.off_sale_at = None             # back on the venue's site
                    seen_rows[key] = existing

        # Future showtimes gone from the venue's site are off sale — most
        # likely sold out (AFI and others just drop a full show). They stay
        # findable and RSVP-able, counted as sold out, until they reappear.
        # Guarded by the non-empty check above so a broken scraper can't take
        # a theatre's schedule off sale; dates the scraper couldn't fetch
        # (rate limits, errors) weren't checked, so their showtimes stay as
        # they are — and so does everything after a partial run (a page
        # failed partway, so a film's showings may just be unread).
        missed = getattr(scraped_movies, 'missed_dates', set())
        partial = getattr(scraped_movies, 'partial', False)
        off_sale_count = kept = 0
        for s in prev_future:
            if (s.movie_id, s.start_time) in scraped_pairs or s.is_cancelled or s.off_sale_at:
                continue
            if partial or s.start_time.date() in missed:
                kept += 1
                continue
            s.off_sale_at = datetime.datetime.utcnow()
            s.is_sold_out = True
            off_sale_count += 1
        if partial:
            print(f"  {cfg.slug}: partial run — kept {kept} unlisted showtime(s) as they were")
        elif missed:
            print(f"  {cfg.slug}: {len(missed)} date(s) not checked this run — kept {kept} showtime(s) on them")
        cancelled_count = sum(1 for s in new_showtimes if s.is_cancelled)

        db.session.flush()

        # Post-sync future state
        future_after = Showtime.query.filter(
            Showtime.theatre_id == theatre.id,
            Showtime.start_time > now,
            Showtime.is_cancelled.isnot(True),
        ).all()
        new_max_date = max((s.start_time for s in future_after), default=None)

        # Only count genuinely-new *future* showtimes toward drop detection
        new_future = [s for s in new_showtimes if s.start_time > now and not s.is_cancelled
                      and (s.movie_id, s.start_time) not in prev_pairs]

        run.status = 'partial' if partial else 'ok'
        run.finished_at = datetime.datetime.utcnow()
        run.new_movies = new_movie_count
        run.new_showtimes = len(new_future)
        run.cancelled_showtimes = cancelled_count
        run.off_sale_showtimes = off_sale_count
        run.prev_max_date = prev_max_date
        run.new_max_date = new_max_date

        _emit_events(db, ScrapeEvent, cfg, theatre, run, new_future, prev_max_date, new_max_date)
        import notify
        on_sale = notify.alert_on_sale(theatre, new_future)     # announced films whose tickets are up
        if prev_max_date is not None:        # a venue's first-ever scrape isn't "just booked"
            had = {s.movie_id for s in prev_future if not s.is_cancelled}
            booked = [s for s in new_future if s.movie_id not in on_sale]
            notify.alert_new_showings(theatre, booked, had)
            notify.alert_favorites(theatre, booked, had)          # Your taste (R13), after the watchlist's

        db.session.commit()
        print(f"  Synced {len(scraped_movies)} movies for {cfg.slug} "
              f"({len(new_future)} new showtimes, {off_sale_count} off sale)")
        return run.id


def _emit_events(db, ScrapeEvent, cfg, theatre, run, new_future, prev_max_date, new_max_date):
    if cfg.announce_mode == 'none' or not new_future:
        return

    extends_horizon = (
        prev_max_date is not None and new_max_date is not None
        and new_max_date > prev_max_date + datetime.timedelta(days=cfg.drop_horizon_days)
    )
    # First-ever scrape of a venue is also a "drop" (whole calendar appears at once)
    is_drop = (len(new_future) >= cfg.drop_min_count
               or extends_horizon
               or prev_max_date is None)

    if is_drop:
        event_type = 'new_drop'
    elif cfg.announce_mode == 'all':
        event_type = 'new_showtimes'
    else:
        return

    import club_stats
    # Summarize the new showtimes per movie for the announcement embed
    by_movie = {}
    for s in new_future:
        by_movie.setdefault(s.movie_id, []).append(s)
    summaries = []
    for movie_id, sts in by_movie.items():
        movie = sts[0].movie
        summaries.append({
            'movie_id': movie_id,
            'title': movie.title if movie else '',
            'poster_url': (movie.poster_url or '') if movie else '',
            'first_showtime': min(s.start_time for s in sts).isoformat(),
            'showtime_count': len(sts),
        })
    summaries.sort(key=lambda x: -x['showtime_count'])

    payload = {
        'theatre_slug': cfg.slug,
        'theatre_name': theatre.name,
        'new_showtime_count': len(new_future),
        'new_movie_count': run.new_movies,
        'cancelled_count': run.cancelled_showtimes,
        'date_min': min(s.start_time for s in new_future).isoformat(),
        'date_max': max(s.start_time for s in new_future).isoformat(),
        'movie_ids': list(by_movie.keys()),
        'movie_summaries': summaries[:10],
        'on_film': sum(1 for s in new_future if club_stats.FILM_PRINT.search(f'{s.format_label or ""} {s.event_label or ""}')),
        'first_scrape': prev_max_date is None,
    }
    db.session.add(ScrapeEvent(
        theatre_id=theatre.id,
        run=run,
        event_type=event_type,
        payload_json=json.dumps(payload),
    ))


def record_scrape_error(cfg, error_text, notify=True):
    """Record a failed scrape as a ScrapeRun + (rate-limited) ScrapeEvent —
    the owner's DM; `notify=False` records the run only."""
    from app import app, db, Theatre, ScrapeRun, ScrapeEvent

    with app.app_context():
        theatre = Theatre.query.filter_by(slug=cfg.slug).first()
        if not theatre:
            return

        run = ScrapeRun(theatre_id=theatre.id, started_at=datetime.datetime.utcnow(),
                        finished_at=datetime.datetime.utcnow(), status='error',
                        error_text=str(error_text)[:2000])
        db.session.add(run)

        # At most one error event per theatre per 24h to avoid bot spam
        cutoff = datetime.datetime.utcnow() - datetime.timedelta(hours=24)
        recent = ScrapeEvent.query.filter(
            ScrapeEvent.theatre_id == theatre.id,
            ScrapeEvent.event_type == 'scrape_error',
            ScrapeEvent.created_at > cutoff,
        ).first()
        if notify and not recent:
            db.session.add(ScrapeEvent(
                theatre_id=theatre.id,
                run=run,
                event_type='scrape_error',
                payload_json=json.dumps({
                    'theatre_slug': cfg.slug,
                    'theatre_name': theatre.name,
                    'error': str(error_text)[:500],
                }),
            ))
        db.session.commit()
