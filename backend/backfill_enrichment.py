"""
Catalog maintenance: clean up film titles, merge duplicate films, label
screenings with their format, and look up films that have no TMDB match yet.
Safe to re-run, and it never triggers Discord announcements.

Unmatched films are retried at most weekly (the scraper does the same); pass
--force to retry all of them now. --refresh re-downloads TMDB/OMDb details for
matched films that haven't had a full refresh yet (TMDB *and* OMDb answered) —
it stops when OMDb refuses (its 1,000-a-day limit), so re-run it the next day
to carry on; --refresh --all redoes every matched film. About two API calls
per film.

--film and --tmdb do one thing only: they say which film at TMDB one that it
dropped is now, when the site couldn't tell (its owner gets a DM with the line
to run). If that film has a page already, the two become one for good.

Usage:
    # Local
    cd backend && ./venv/bin/python backfill_enrichment.py [--force] [--refresh [--all]]

    # Inside the production container
    sudo docker exec cinemaclub-backend python backfill_enrichment.py [--force] [--refresh [--all]]
    sudo docker exec cinemaclub-backend python backfill_enrichment.py --film 123 --tmdb 45678
"""

import argparse
import datetime
import time

from app import app, db, prepare_db, Movie, MovieAlias, Showtime
import enrich
import film_facts
from enrich import enrich_by_tmdb_id, enrich_movie
from scrapers.base import event_label, parse_movie_title
from scrapers.sync import (_apply_movie_fields, adopt_matched_title, consolidate_catalog,
                           enrichment_due, lookup_film)


def _report(stats):
    print(f"  retitled {stats['retitled']}, merged {stats['merged']}, "
          f"labelled {stats['labelled']} screenings")


def lookup_unmatched(force=False):
    with app.app_context():
        movies = [m for m in Movie.query.filter(Movie.tmdb_id.is_(None)).all()
                  if enrichment_due(m, force)]
        print(f"Looking up {len(movies)} unmatched films…")
        matched = 0
        for i, movie in enumerate(movies, 1):
            print(f"[{i}/{len(movies)}] {movie.title}")
            labels = [a.title for a in MovieAlias.query.filter_by(movie_id=movie.id)] or [movie.title]
            labels.sort(key=lambda t: parse_movie_title(t)[1] is None)  # "(YYYY)" labels first
            data = label = None
            for label in labels:
                data = lookup_film(enrich_movie, label, movie.release_year)
                if data:
                    break
            movie.enrich_attempted_at = datetime.datetime.utcnow()
            if data:
                old = adopt_matched_title(movie, data, label)
                if old:
                    Showtime.query.filter_by(movie_id=movie.id, event_label=None).update(
                        {'event_label': event_label(old, movie.title)})
                _apply_movie_fields(movie, {}, data)
                matched += 1
            if i % 10 == 0:
                db.session.commit()
                time.sleep(0.5)   # stay well inside TMDB's rate limit
        db.session.commit()
        print(f"Matched {matched} of {len(movies)}.")


def refresh_matched(everything=False):
    """Re-apply TMDB/OMDb details to matched films not refreshed yet (TMDB and
    OMDb both answered) — or with `everything`, all of them. Stops when OMDb
    refuses (its 1,000-a-day limit): run it again tomorrow and it carries on."""
    with app.app_context():
        q = Movie.query.filter(Movie.tmdb_id.isnot(None))
        if not everything:
            q = q.filter(Movie.details_refreshed_at.is_(None))
        movies = q.order_by(Movie.id).all()
        print(f"Refreshing details for {len(movies)} matched films"
              + ("…" if everything else " not refreshed yet (--all for every one)…"))
        refreshed = 0
        for i, movie in enumerate(movies, 1):
            if enrich.omdb_limited():
                print(f"OMDb's daily limit is reached — stopped with {len(movies) - i + 1} to go. "
                      "Run --refresh again tomorrow; it carries on from here.")
                break
            data = enrich_by_tmdb_id(movie.tmdb_id, movie.title)
            if data:
                _apply_movie_fields(movie, {}, data)
                refreshed += bool(data.get('omdb_ok'))
            if i % 10 == 0:
                db.session.commit()
                time.sleep(0.5)
        db.session.commit()
        print(f"Refreshed {refreshed} of {len(movies)}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument('--force', action='store_true',
                        help='retry every unmatched film, ignoring the weekly retry window')
    parser.add_argument('--refresh', action='store_true',
                        help='re-download details for matched films not refreshed yet')
    parser.add_argument('--all', action='store_true', help='with --refresh: every matched film')
    parser.add_argument('--film', type=int, metavar='PAGE', help='a film TMDB dropped, by the number in its page\'s address')
    parser.add_argument('--tmdb', type=int, metavar='NUMBER', help='with --film: the number it has at TMDB now')
    args = parser.parse_args()
    if (args.film is None) != (args.tmdb is None):
        parser.error('--film and --tmdb go together')

    prepare_db()                          # a database the new code hasn't started on yet: migrate it first
    if args.film is not None:
        with app.app_context():
            print(film_facts.link(args.film, args.tmdb))
        return
    print('Cleaning up the catalog…')
    _report(consolidate_catalog())
    lookup_unmatched(force=args.force)
    if args.refresh:
        refresh_matched(everything=args.all)
    print('Merging films matched in this run…')
    _report(consolidate_catalog())


if __name__ == '__main__':
    main()
