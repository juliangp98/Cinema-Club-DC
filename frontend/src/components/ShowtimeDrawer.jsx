import { useState, useEffect, useCallback, useRef } from "react";
import { Link } from "react-router-dom";
import Sheet from "../ui/Sheet";
import TicketRow from "../ui/TicketRow";
import Avatar from "../ui/Avatar";
import { personPath } from "../ui/PersonLink";
import ReactionBar from "./ReactionBar";
import ScreeningNotes from "../ui/ScreeningNotes";
import ChatSection from "./ChatSection";
import { useShell } from "../shell/AppShell";
import { WatchDiscordPrompt } from "../ui/DiscordShare";
import { WatchAlertPrompt, watchPromptOf } from "../ui/AlertPrompts";
import Poster from "../ui/Poster";
import { pictureAt } from "../ui/pictures";
import { metaLine, RatingBadges, Awards, CastScroll, Trailer, parseAwards } from "./film/FilmInfo";
import { getJson, toggleWatch } from "../api";
import { groupParam } from "../scope";
import { CardState } from "../ui/Loading";
import ActionError, { useAction } from "../ui/ActionError";

// Collapsible accordion section used for the sheet's informational blocks.
function Collapsible({ title, count, defaultOpen = false, children }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="drawer-section">
      <button type="button" className="drawer-section-toggle" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <span>
          {title}
          {count != null && <span className="drawer-section-count"> ({count})</span>}
        </span>
        <span className="drawer-section-caret">{open ? "▴" : "▾"}</span>
      </button>
      {open && <div className="drawer-section-body">{children}</div>}
    </div>
  );
}

function dedupeUsers(showtimes, field) {
  const seen = new Map();
  for (const s of showtimes) for (const a of (s[field] || [])) seen.set(a.id, a);
  return [...seen.values()];
}

// One screening (or a day's screenings of a film at one theatre): the
// tickets to RSVP to, who's going, the discussion, and the film's details —
// with a link to the film page for every other showing. In public mode (no
// club, R5a) there's no discussion or who's going, just anonymous counts; your
// RSVP, watchlist and reactions are personal (a visitor's first one makes a
// private guest profile, R5b).
export default function ShowtimeDrawer({ showtimes, user, groupId, apiBase, onClose, onRsvp, onAttendance }) {
  const primary = showtimes[0];
  const { theatre } = primary;
  const [film, setFilm] = useState(null);                        // its cast, awards, trailer… (a calendar tile comes without)
  const movie = film?.id === primary.movie.id ? film : primary.movie;
  const [reactions, setReactions] = useState(primary.reactions || {});
  const shell = useShell();
  const [watching, setWatching] = useState(user ? null : false); // null until we know
  const [watchLost, setWatchLost] = useState(null);              // why we couldn't find out
  const [watchError, runWatch] = useAction();
  const watchPicked = useRef(false);           // you've tapped it: an older answer doesn't change it back
  const [watchPrompt, setWatchPrompt] = useState(null);          // {alerts, digest}: what to ask after a watchlist add
  const [heroOk, setHeroOk] = useState(true);

  // The film in full, and whether it's on your watchlist. (The film page's own data, so that opens at once too.)
  const checkWatch = useCallback(() => {
    setWatchLost(null);
    getJson(`${apiBase}/api/films/${movie.id}?${groupParam(groupId)}`)
      .then(d => {
        setFilm(d.movie);
        if (user && !watchPicked.current) setWatching(!!d.viewer_wants);
      })
      .catch(e => { if (user) setWatchLost(e); });
  }, [apiBase, movie.id, groupId, user]);
  useEffect(() => { checkWatch(); }, [checkWatch]);

  useEffect(() => {
    setReactions(primary.reactions || {});
    setHeroOk(true);
  }, [primary]);

  async function onWatch() {      // (not "toggleWatch": that's the shared call it makes)
    const was = watching;
    watchPicked.current = true;
    const d = await runWatch(async () => {
      if (!user) await shell.ensureProfile();
      setWatching(!was);
      return toggleWatch(apiBase, movie.id);
    }, "Couldn't change your watchlist. Try again.");
    setWatching(d ? d.watching : was);
    if (d) setWatchPrompt(watchPromptOf(d));
  }

  const club = !!groupId;
  const interest = primary.interest || {};
  // Outside a club, your RSVP is private (a guest's lives in this browser until they keep it).
  const here = encodeURIComponent(window.location.pathname + window.location.search);
  const readOnly = club && shell && !shell.canParticipate;          // read-only in this club (R5c)
  const rsvpNote = readOnly ? { text: "You're read-only in this club." } : club ? null : user?.is_guest
    ? { text: "Only you see your plans (saved in this browser).", to: `/signin?next=${here}`, label: "Keep your profile" }
    : { text: "Only you see your plans." };
  const personal = fn => async (...args) => {
    if (!club) await shell.ensureProfile();
    return fn?.(...args);
  };
  const going = dedupeUsers(showtimes, "attendees");
  const maybes = dedupeUsers(showtimes, "maybes");
  const heroImage = movie.backdrop_url || movie.poster_url || "";
  const meta = metaLine(movie);
  const hasTrailer = !!(movie.trailer_key || movie.trailer_link);

  return (
    <Sheet onClose={onClose} label={movie.title} className="drawer">
      {/* Hero banner: backdrop, or the poster blurred as a fallback; a plain
          banner if the image is missing or fails to load. */}
      {heroImage && heroOk ? (
        <div className={`drawer-hero${!movie.backdrop_url ? " poster-fallback" : ""}`}>
          <img className="drawer-backdrop" {...pictureAt(heroImage, "min(100vw, 460px)")} alt="" onError={() => setHeroOk(false)} />
          <div className="drawer-backdrop-fade" />
        </div>
      ) : (
        <div className="drawer-hero drawer-hero-blank"><div className="drawer-backdrop-fade" /></div>
      )}

      <div className="drawer-content">
        <div className="drawer-header">
          <Poster movie={movie} className="drawer-poster-thumb" wide={68} alt={movie.title} loading="eager" />
          <div className="drawer-header-text">
            <div className="drawer-badge-row">
              <Link className="drawer-theatre-badge" data-theatre={theatre.slug} style={{ "--tcolor": theatre.color }}
                    to={`/theatres/${theatre.slug}`} onClick={onClose} title={`About ${theatre.name}`}>
                {theatre.name}
              </Link>
              {movie.content_rating && <span className="drawer-content-rating">{movie.content_rating}</span>}
              {primary.recommended && <span className="drawer-rec-badge">&#9733; For you</span>}
            </div>
            <h2 className="drawer-title">{movie.title}</h2>
            {movie.tagline && <p className="drawer-tagline">{movie.tagline}</p>}
            {meta && <p className="drawer-meta">{meta}</p>}
          </div>
        </div>

        <div className="drawer-ratings-row">
          <RatingBadges movie={movie} />
          {watching !== null && (
            <button
              className={`btn btn-sm drawer-watch${watching ? " btn-primary" : ""}`}
              onClick={onWatch}
              title={watching ? "On your watchlist: the digest tells you when it's playing" : "Add to watchlist"}
            >
              {watching ? "✓ On your watchlist" : "＋ Watchlist"}
            </button>
          )}
          {watching === null && watchLost && <CardState what="your watchlist" error={watchLost} onRetry={checkWatch} />}
        </div>
        <ActionError>{watchError}</ActionError>
        {watching && watchPrompt && (
          (watchPrompt.alerts
            ? <WatchAlertPrompt apiBase={apiBase} movieId={movie.id} digest={watchPrompt.digest} onDone={() => setWatchPrompt(null)} />
            : <WatchDiscordPrompt apiBase={apiBase} movieId={movie.id} onDone={() => setWatchPrompt(null)} />)
        )}

        <div className="drawer-tickets">
          {showtimes.map(s => (
            <TicketRow key={s.id} showtime={{ ...s, theatre }} apiBase={apiBase} groupId={readOnly ? null : groupId}
                       onRsvp={readOnly ? undefined : personal(onRsvp)} onAttendance={user ? onAttendance : undefined}
                       rsvpNote={rsvpNote} showTheatre={false} />
          ))}
          <Link className="drawer-film-link" to={`/films/${movie.id}`} onClick={onClose}>
            All showings &amp; film details →
          </Link>
        </div>

        {club && <ScreeningNotes apiBase={apiBase} groupId={groupId}
                                 showtimeId={(showtimes.find(s => s.user_attendance === "went") || primary).id} />}

        {(going.length > 0 || maybes.length > 0) && (
          <Collapsible title="Who's going" count={going.length + maybes.length} defaultOpen>
            {[["Going", going], ["Maybe", maybes]].filter(([, list]) => list.length).map(([label, list]) => (
              <div key={label} className="drawer-who">
                <span className="drawer-section-label">{label} ({list.length})</span>
                <div className="attendee-list">
                  {list.map(a => (
                    <Link key={a.id} to={personPath(a.id)} onClick={onClose}
                          className={`attendee-chip clickable${label === "Maybe" ? " maybe" : ""}`}>
                      <Avatar user={a} size={24} />
                      {a.name}
                    </Link>
                  ))}
                </div>
              </div>
            ))}
          </Collapsible>
        )}

        {!club && (interest.going || interest.want) && (
          <p className="drawer-interest">
            {[interest.going && `${interest.going} people going`, interest.want && `${interest.want} want to see it`].filter(Boolean).join(" · ")}
          </p>
        )}

        {!club && (
          <div className="drawer-public-reactions">
            <ReactionBar reactions={reactions} showtimeId={primary.id} groupId={null} apiBase={apiBase} onUpdate={setReactions}
                         beforeReact={shell.ensureProfile} />
          </div>
        )}

        {club && <Collapsible title="Reactions & discussion" defaultOpen>
          <ReactionBar reactions={reactions} showtimeId={primary.id} groupId={groupId} apiBase={apiBase} onUpdate={setReactions}
                       readOnly={readOnly} />
          <ChatSection showtimeId={primary.id} groupId={groupId} apiBase={apiBase}
                       discordThreadUrl={primary.discord_thread_url} discord={readOnly ? null : primary.discord} readOnly={readOnly} onLeave={onClose} />
        </Collapsible>}

        {(movie.description || (!movie.cast?.length && movie.starring)) && (
          <Collapsible title="About" defaultOpen>
            {movie.description && <p className="drawer-desc">{movie.description}</p>}
            {!movie.cast?.length && movie.starring && <p className="drawer-starring">Starring {movie.starring}</p>}
          </Collapsible>
        )}
        {parseAwards(movie.awards) && <Collapsible title="Awards"><Awards movie={movie} /></Collapsible>}
        {movie.cast?.length > 0 && (
          <Collapsible title="Cast" count={movie.cast.length}><CastScroll cast={movie.cast} /></Collapsible>
        )}
        {hasTrailer && <Collapsible title="Trailer"><Trailer movie={movie} /></Collapsible>}
      </div>
    </Sheet>
  );
}
