"""Critics' scores and Oscars for the games' films, from OMDb: the best-known films of the pool, a few an hour and so many
a day (its limit is one for the whole site), once each. Our own films have theirs already (enrich.py). Kept with the rest
of a film's facts (FilmFacts.critics, .oscars), for Higher or lower (compare.py)."""
import compare
import enrich

A_DAY, A_TURN = 300, 14             # asked of OMDb in a day, and in an hour
MOST = 2000                         # of the pool, the best known


def wanted():
    """[(TMDB's id, IMDb's, title, year)] OMDb hasn't been asked about, the best known first."""
    from app import db, FilmFacts, Movie, PoolFilm
    ours = {tid for tid, in db.session.query(Movie.tmdb_id).filter(Movie.tmdb_id.isnot(None), Movie.ratings_json.isnot(None))}
    best = db.session.query(PoolFilm.tmdb_id, PoolFilm.title, PoolFilm.year).order_by(PoolFilm.vote_count.desc()).limit(MOST).all()
    known = {tid: imdb for tid, imdb in db.session.query(FilmFacts.tmdb_id, FilmFacts.imdb_id).filter(FilmFacts.imdb_id.isnot(None), FilmFacts.scores_at.is_(None))}
    return [(tid, known[tid], title, year) for tid, title, year in best if tid in known and tid not in ours]


def ours():
    """The Oscars our own films won, from what OMDb said when they were listed: no lookups. How many."""
    from app import db, FilmFacts, Movie, _utcnow_naive
    rows = db.session.query(FilmFacts, Movie.awards).join(Movie, Movie.tmdb_id == FilmFacts.tmdb_id).filter(
        Movie.awards.isnot(None), FilmFacts.scores_at.is_(None), Movie.ratings_json.isnot(None)).all()
    for facts, awards in rows:
        facts.oscars, facts.scores_at = compare.oscars_in(awards), _utcnow_naive()
    db.session.commit()
    return len(rows)


def stock():
    """This hour's few (made_ahead.py). How many it kept."""
    import discover
    import json
    from types import SimpleNamespace
    from ai_shared import spend_today
    from app import db, FilmFacts, _utcnow_naive
    n = ours()
    for tid, imdb_id, title, year in wanted()[:A_TURN]:
        db.session.commit()                                  # nothing's held open while it's asked
        if not enrich.omdb_ready() or not spend_today('film_scores', A_DAY):
            break
        said = enrich._omdb(title, year, imdb_id, timeout=8)
        if said is enrich.OMDB_FAILED:
            break
        facts = db.session.get(FilmFacts, tid)
        if facts:
            ratings = [{'source': r.get('Source'), 'value': r.get('Value')} for r in (said or {}).get('Ratings') or []]
            facts.critics = discover._ratings(SimpleNamespace(ratings_json=json.dumps(ratings))).get('RT')
            facts.oscars, facts.scores_at = compare.oscars_in((said or {}).get('Awards')), _utcnow_naive()
            db.session.commit()
            n += 1
    return n
