import { ChallengeCard } from "../components/Challenges";
import { TournamentCard } from "../components/Tournaments";
import { Fragment, useState, useEffect, useCallback, useRef } from "react";
import { Link, useNavigate } from "react-router-dom";
import ShowtimeDrawer from "../components/ShowtimeDrawer";
import ReactionBar from "../components/ReactionBar";
import ChatSection from "../components/ChatSection";
import ActionError from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import { useOpenShowtime } from "../shell/useShowtimeSheet";
import { useShell } from "../shell/AppShell";
import { AvatarFace, initialsStyle } from "../ui/Avatar";
import Icon from "../ui/Icon";
import Poster from "../ui/Poster";
import DiaryNote from "../ui/DiaryNote";
import PaperTicket, { PaperStrip } from "../ui/PaperTicket";
import PersonLink, { personPath } from "../ui/PersonLink";
import { ago, dayDate, dayDateTime, hasStarted, time } from "../dates";
import { changed, getJson, send, rsvp, attend } from "../api";
import { NOTE_TAGS } from "../ui/ScreeningNotes";

const timeAgo = ago, formatWhen = dayDateTime;

// "You, Ana +2" — the viewer reads as "You".
// Members by name, each a link to their page (R15): "You", "Ana and Bo",
// "Ana, Bo and Cy", "Ana, Bo +3".
function Names({ users, viewerId, max = 2 }) {
  const shown = users.slice(0, max);
  const extra = users.length - shown.length;
  return <>{shown.map((u, i) => (
    <Fragment key={u.id}>
      {i > 0 && (i === shown.length - 1 && !extra ? " and " : ", ")}
      {u.id === viewerId ? "You" : <PersonLink user={u} />}
    </Fragment>
  ))}{extra > 0 && ` +${extra}`}</>;
}

const Who = ({ user, viewerId }) => (user.id === viewerId ? "You" : <PersonLink user={user} />);

const pluralVerb = (users, viewerId, one, many) =>
  users.length === 1 && users[0].id !== viewerId ? one : many;

const ACTIVITY = {
  rsvp: (a, you) => (a.detail === "maybe" ? "might go" : you ? "are going" : "is going"),
  went: () => "went",
  comment: () => "commented",
  reaction: a => `reacted ${a.detail}`,
  note: a => `noted ${NOTE_TAGS[a.detail]?.[0] || ""} ${NOTE_TAGS[a.detail]?.[1] || "the screening"}`,
  kernels: (a, you, viewerId) => {
    const to = a.detail.to.id === viewerId ? "you" : a.detail.to.name;
    return a.detail.amount > 0 ? `gave ${to} ${a.detail.amount} 🍿` : `took ${-a.detail.amount} 🍿 from ${to}`;
  },
};

// Kernels members give each other for what they did on a screening (R10b).
const DID = { went: "went", going: "is going", maybe: "might go", commented: "commented", reacted: "reacted" };
const signed = n => (n > 0 ? `+${n}` : String(n));

export function KernelPanel({ people, allowance, error, busy, onToss }) {
  return (
    <div className="kernel-panel">
      <p className="kernel-allowance">
        This week you have <strong>{allowance.give_left}</strong> to give and <strong>{allowance.take_left}</strong> to take.
        <span className="ui-hint"> Up to 3 each per screening (or take 1). Resets Monday.</span>
      </p>
      <ul className="kernel-rows">
        {people.map(p => (
          <li key={p.user.id} className="kernel-row">
            <span className="kernel-who"><strong><PersonLink user={p.user} /></strong> {DID[p.did]}</span>
            <span className="kernel-net" title="Kernels from members for this screening">{signed(p.net)} 🍿</span>
            <span className="kernel-buttons" role="group" aria-label={`Kernels for ${p.user.name}`}>
              <button type="button" className="kernel-btn" onClick={() => onToss(p.user.id, -1)}
                      disabled={busy || p.mine <= -1 || (p.mine <= 0 && allowance.take_left < 1)}
                      aria-label={p.mine > 0 ? `Give ${p.user.name} one less kernel` : `Take a kernel from ${p.user.name}`}>−</button>
              <span className="kernel-mine" aria-live="polite">{p.mine ? `${signed(p.mine)} from you` : "0 from you"}</span>
              <button type="button" className="kernel-btn" onClick={() => onToss(p.user.id, 1)}
                      disabled={busy || p.mine >= 3 || (p.mine >= 0 && allowance.give_left < 1)}
                      aria-label={p.mine < 0 ? `Give back the kernel you took from ${p.user.name}` : `Give ${p.user.name} a kernel`}>+</button>
            </span>
          </li>
        ))}
      </ul>
      <ActionError>{error}</ActionError>
    </div>
  );
}

function Avatars({ users, max = 5 }) {
  return (
    <span className="feed-avatars">
      {users.slice(0, max).map(u => (
        <Link key={u.id} to={personPath(u.id)} className="feed-avatar" style={initialsStyle(u.avatar_color)}
              title={u.discord_only ? `${u.name} (Discord)` : u.name} aria-label={`${u.name}'s profile`}>
          <AvatarFace user={u} />
        </Link>
      ))}
    </span>
  );
}

// `icon`: which game or list a card is from, where the feed mixes them all.
function CardHead({ at, icon, children }) {
  return (
    <div className="feed-card-top">
      <span className="feed-kicker">{icon && <Icon name={icon} size={16} />}{children}</span>
      <time className="feed-time" dateTime={at}>{timeAgo(at)}</time>
    </div>
  );
}

function ScreeningCard({ card, viewerId, groupId, apiBase, expanded, onToggle, onOpen, onReactions,
                        allowance, onToss, readOnly }) {
  const [kernelsOpen, setKernelsOpen] = useState(false);
  const [kernelError, setKernelError] = useState(null);
  const [kernelBusy, setKernelBusy] = useState(false);     // one give/take at a time, so answers land in order
  const kernelPeople = card.kernels?.people || [];
  const s = card.showtime;
  const past = hasStarted(s);
  const going = s.attendees || [];
  const maybes = s.maybes || [];
  let headline;
  if (past && card.went.length) headline = <><Names users={card.went} viewerId={viewerId} /> went</>;
  else if (past && going.length) {
    headline = <><Names users={going} viewerId={viewerId} /> {pluralVerb(going, viewerId, "was", "were")} going</>;
  } else if (going.length || maybes.length) {
    headline = <>
      {going.length > 0 && <><Names users={going} viewerId={viewerId} /> {pluralVerb(going, viewerId, "is", "are")} going</>}
      {going.length > 0 && maybes.length > 0 && " · "}
      {maybes.length > 0 && <><Names users={maybes} viewerId={viewerId} /> maybe</>}
    </>;
  } else headline = "Talking about";
  const latest = card.activity[0];
  const reactions = Object.entries(s.reactions || {});
  const people = [...new Map([...card.went, ...going, ...maybes].map(u => [u.id, u])).values()];
  const went = past && card.went.length > 0;            // someone kept the ticket: the card is one
  const notes = card.notes?.length > 0 && (
    <div className="feed-activity feed-notes">
      {card.notes.slice(0, 4).map(t => `${t.emoji} ${t.label}${t.count > 1 ? ` ×${t.count}` : ""}`).join(" · ")}
    </div>
  );
  const activity = latest && !(went && latest.kind === "went") && (
    <div className="feed-activity">
      <Who user={latest.user} viewerId={viewerId} /> {ACTIVITY[latest.kind]?.(latest, latest.user.id === viewerId, viewerId)}
    </div>
  );
  const alone = went && card.went.length === 1 && card.letterboxd?.length === 1 && card.letterboxd[0].user.id === card.went[0].id;
  const diary = card.letterboxd?.length > 0 && (
    <div className={went ? "paper-note" : "feed-activity feed-diary"}>
      {card.letterboxd.map(r => <DiaryNote key={r.user.id} log={r} who={!alone && <Who user={r.user} viewerId={viewerId} />} />)}
    </div>
  );
  const theatre = { slug: s.theatre?.slug, color: s.theatre?.color, name: s.theatre?.short_name || s.theatre?.name };

  return (
    <article className={`feed-card${went ? " feed-card-went" : ""}`}>
      <CardHead at={card.at}>{headline}</CardHead>
      {went ? (
        <>
          <PaperTicket title={s.movie.title} at={s.start_time} theatre={{ ...theatre, name: s.theatre?.name }} format={s.format_label}
                       poster={s.movie.poster_url} onOpen={onOpen}>{diary}</PaperTicket>
          {people.length > 1 && <Avatars users={people} />}
          {activity}{notes}
        </>
      ) : (
        <div className="feed-card-main">
          <button type="button" className="feed-poster" onClick={onOpen} aria-label={`Open ${s.movie.title}`}>
            <Poster movie={s.movie} className="feed-poster-img" wide={56} />
          </button>
          <div className="feed-card-body">
            <button type="button" className="feed-title" onClick={onOpen}>{s.movie.title}</button>
            <PaperStrip at={s.start_time} theatre={theatre} format={s.format_label} />
            {people.length > 0 && <Avatars users={people} />}
            {activity}{notes}{diary}
          </div>
        </div>
      )}

      {expanded ? (
        <div className="feed-discussion">
          <ReactionBar reactions={s.reactions || {}} showtimeId={s.id} groupId={groupId} apiBase={apiBase} onUpdate={onReactions}
                       readOnly={readOnly} />
          <ChatSection showtimeId={s.id} groupId={groupId} apiBase={apiBase}
                       discordThreadUrl={s.discord_thread_url} discord={readOnly ? null : s.discord} readOnly={readOnly} />
        </div>
      ) : (
        <>
          {card.latest_comment && (
            <button type="button" className="feed-comment" onClick={onToggle}>
              <span className="feed-comment-author">
                {card.latest_comment.user.id === viewerId ? "You" : card.latest_comment.user.name}
              </span>{" "}
              {card.latest_comment.body}
            </button>
          )}
          {reactions.length > 0 && (
            <div className="feed-reactions">
              {reactions.map(([emoji, r]) => (
                <span key={emoji} className={`feed-reaction${r.user_reacted ? " mine" : ""}`}>{emoji} {r.count}</span>
              ))}
            </div>
          )}
        </>
      )}

      {kernelsOpen && kernelPeople.length > 0 && allowance && (
        <KernelPanel people={kernelPeople} allowance={allowance} error={kernelError} busy={kernelBusy}
                     onToss={async (uid, delta) => {
                       setKernelBusy(true);
                       setKernelError(await onToss(card.showtime.id, uid, delta));
                       setKernelBusy(false);
                     }} />
      )}

      <div className="feed-actions">
        <button type="button" className="btn btn-sm" onClick={onToggle} aria-expanded={expanded}>
          {expanded ? "Hide discussion" : `Discuss${s.message_count ? ` (${s.message_count})` : ""}`}
        </button>
        {kernelPeople.length > 0 && allowance && (
          <button type="button" className="btn btn-sm feed-kernels-btn" aria-expanded={kernelsOpen}
                  onClick={() => { setKernelsOpen(o => !o); setKernelError(null); }}>
            Kernels
          </button>
        )}
        <button type="button" className="btn btn-sm" onClick={onOpen}>Open screening</button>
        {s.discord_thread_url && (
          <a className="btn btn-sm" href={s.discord_thread_url} target="_blank" rel="noreferrer">In Discord</a>
        )}
      </div>
    </article>
  );
}

function WatchlistCard({ card, viewerId, onOpenShowtime }) {
  const { movie, users, next } = card;
  const youAdded = users.some(u => u.id === viewerId);
  const whose = users.length === 1 ? (youAdded ? "your watchlist" : "their watchlist") : "their watchlists";
  const others = card.wanters - users.length;
  return (
    <article className="feed-card">
      <CardHead at={card.at} icon="watchlist"><Names users={users} viewerId={viewerId} /> added this to {whose}</CardHead>
      <div className="feed-card-main">
        <Link className="feed-poster" to={`/films/${movie.id}`} aria-label={movie.title}>
          <Poster movie={movie} className="feed-poster-img" wide={56} />
        </Link>
        <div className="feed-card-body">
          <Link className="feed-title" to={`/films/${movie.id}`}>
            {movie.title}{movie.release_year ? ` (${movie.release_year})` : ""}
          </Link>
          <div className="feed-meta">
            {next ? `Next: ${formatWhen(next.start_time)} · ${next.theatre}` : "No showings scheduled yet"}
          </div>
          <Avatars users={users} />
          {(others > 0 || (card.viewer_wants && !youAdded)) && (
            <div className="feed-activity">
              {others > 0 && `${others} more ${others === 1 ? "member wants" : "members want"} to see it`}
              {others > 0 && card.viewer_wants && !youAdded && " · "}
              {card.viewer_wants && !youAdded && "on your watchlist too"}
            </div>
          )}
        </div>
      </div>
      {next && (
        <div className="feed-actions">
          <button type="button" className="btn btn-sm" onClick={() => onOpenShowtime(next.showtime_id)}>
            Open next showing
          </button>
        </div>
      )}
    </article>
  );
}

// The films someone said they watched in a day, in the club's channel: Filmlinkd posted
// their Letterboxd, or they typed it themselves (at a screening of ours: on that screening's card instead).
const FEW_FILMS = 4;
function FilmsCard({ card, viewerId }) {
  const { user, films } = card;
  const [all, setAll] = useState(false);
  const shown = all ? films : films.slice(0, FEW_FILMS);
  return (
    <article className="feed-card">
      <CardHead at={card.at}><Who user={user} viewerId={viewerId} /> watched {films.length === 1 ? "a film" : `${films.length} films`}</CardHead>
      {shown.map(f => {
        const title = `${f.title}${f.year ? ` (${f.year})` : ""}`;
        const place = f.theatre || { home: "At home", theatre: "At a theatre" }[f.place];
        const poster = <Poster movie={f} className="feed-poster-img" wide={56} />;
        return (
          <div key={f.stub_id} className="feed-card-main">
            {f.movie_id ? <Link className="feed-poster" to={`/films/${f.movie_id}`} aria-label={f.title}>{poster}</Link> : <span className="feed-poster">{poster}</span>}
            <div className="feed-card-body">
              {f.movie_id ? <Link className="feed-title" to={`/films/${f.movie_id}`}>{title}</Link> : <span className="feed-title">{title}</span>}
              <div className="feed-meta">{[place, f.format_label, dayDate(`${f.seen_on}T12:00`)].filter(Boolean).join(" · ")}</div>
              <DiaryNote log={f} className="feed-diary" />
            </div>
          </div>
        );
      })}
      {!all && films.length > FEW_FILMS && (
        <div className="feed-actions"><button type="button" className="btn btn-sm" onClick={() => setAll(true)}>Show {films.length - FEW_FILMS} more</button></div>
      )}
    </article>
  );
}

const POLL_HEADLINE = {
  open: p => `New poll${p.creator ? ` from ${p.creator}` : ""}`,
  closed: () => "Voting closed",
  scored: () => "Results are in",
};

function PollCard({ card, onOpenPoll }) {
  const p = card.poll;
  const open = p.status === "open";
  return (
    <article className="feed-card">
      <CardHead at={card.at} icon="poll">{(POLL_HEADLINE[p.status] || POLL_HEADLINE.open)(p)}</CardHead>
      <div className="feed-card-body">
        <button type="button" className="feed-title" onClick={onOpenPoll}>{p.title}</button>
        <div className="feed-meta">
          {p.categories} {p.categories === 1 ? "category" : "categories"} · {card.voters} voted
        </div>
        {open && !card.you_voted && <div className="feed-activity nudge">You haven't voted yet</div>}
      </div>
      <div className="feed-actions">
        <button type="button" className="btn btn-sm" onClick={onOpenPoll}>
          {open ? (card.you_voted ? "Change your picks" : "Vote") : p.status === "scored" ? "See results" : "See poll"}
        </button>
      </div>
    </article>
  );
}

// A club-visible challenge (opened → decided, updated in place like a poll).
function ChallengeFeedCard({ card, onOpen }) {
  const c = card.challenge;
  const head = c.status === "done" ? `${c.players.filter(p => p.winner).map(p => p.user.name).join(" and ")} won a challenge`
    : `${c.created_by.name} started a challenge`;
  return (
    <article className="feed-card">
      <CardHead at={card.at} icon="challenge">{head}</CardHead>
      <div className="feed-card-body"><ChallengeCard c={c} onOpen={onOpen} /></div>
    </article>
  );
}

// A club-visible tournament (entries → under way → decided, updated in place).
function TournamentFeedCard({ card, onOpen }) {
  const t = card.tournament;
  const champ = t.players.find(p => p.place === 1);
  const head = t.status === "done" ? `${champ?.user.name || "Someone"} won the tournament`
    : t.status === "running" ? `The ${t.format_label.toLowerCase()} tournament is under way`
    : `${t.created_by.name} started a tournament`;
  return (
    <article className="feed-card">
      <CardHead at={card.at} icon="tournament">{head}</CardHead>
      <div className="feed-card-body"><TournamentCard t={t} onOpen={onOpen} /></div>
    </article>
  );
}

function JoinedCard({ card, viewerId }) {
  const viaDiscord = card.users.filter(u => u.discord_only).length;
  return (
    <article className="feed-card">
      <CardHead at={card.at}><Names users={card.users} viewerId={viewerId} max={3} /> joined the club</CardHead>
      <div className="feed-card-body">
        <Avatars users={card.users} max={8} />
        {viaDiscord > 0 && (
          <div className="feed-activity">
            {viaDiscord === card.users.length ? "via Discord" : `${viaDiscord} via Discord`}
          </div>
        )}
      </div>
    </article>
  );
}

// Who got bingo on a month's card (R10e).
function BingoFeedCard({ card, viewerId }) {
  const lines = card.winners.filter(w => w.kind === "line").map(w => w.user);
  const full = card.winners.filter(w => w.kind === "full").map(w => w.user);
  return (
    <article className="feed-card feed-recap">
      <CardHead at={card.at} icon="bingo">Repertory bingo · {card.month_label}</CardHead>
      <div className="feed-card-body">
        <Avatars users={card.winners.map(w => w.user)} max={8} />
        {full.length > 0 && <div className="feed-activity"><Names users={full} viewerId={viewerId} max={3} /> filled the whole card</div>}
        {lines.length > 0 && <div className="feed-activity"><Names users={lines} viewerId={viewerId} max={3} /> got bingo</div>}
      </div>
    </article>
  );
}

// Monday's "last week in the club" (R10c).
function RecapCard({ card, viewerId, onOpenShowtime }) {
  const r = card.recap;
  const monday = new Date(`${r.week_of}T00:00`);
  const from = new Date(monday.getTime() - 7 * 864e5);
  const span = `${from.toLocaleDateString(undefined, { month: "short", day: "numeric" })} – ${
    new Date(monday.getTime() - 864e5).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;
  const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
  return (
    <article className="feed-card feed-recap">
      <CardHead at={card.at}>Last week in the club · {span}</CardHead>
      <ul className="recap-lines">
        {r.checkins > 0 && (
          <li>{plural(r.people_out, "member")} went out — {plural(r.checkins, "check-in")}
            {r.crew_nights > 0 && `, ${plural(r.crew_nights, "crew night")}`}</li>
        )}
        {r.top && (
          <li>
            Most seen:{" "}
            <button type="button" className="linkish" onClick={() => onOpenShowtime(r.top.screening.showtime_id)}>
              {r.top.screening.title}
            </button>{" "}
            ({r.top.screening.theatre}) — <Names users={r.top.users} viewerId={viewerId} max={3} />
          </li>
        )}
        {r.kernels.length > 0 && (
          <li>Most kernels from members: {r.kernels.map((k, i) => (
            <span key={k.user.id}>{i > 0 && ", "}
              {k.user.id === viewerId ? "you" : <PersonLink user={k.user} />} +{k.amount}</span>
          ))}</li>
        )}
        {r.polls.map(p => (
          <li key={p.id}><Link to={`/polls/${p.id}`}>{p.title}</Link> was scored{p.winner && ` — ${p.winner} came out on top`}</li>
        ))}
        {(r.plans > 0 || r.comments > 0) && (
          <li>{[r.plans > 0 && `${plural(r.plans, "plan")} made`, r.comments > 0 && `${plural(r.comments, "comment")}`]
            .filter(Boolean).join(" · ")}</li>
        )}
        {r.bingo?.length > 0 && <li>Bingo: <Names users={r.bingo} viewerId={viewerId} max={4} /></li>}
        {r.joined.length > 0 && <li>Welcome, <Names users={r.joined} viewerId={viewerId} max={4} /></li>}
      </ul>
    </article>
  );
}

// Monday's digest (Club settings → Theatres): the week's picks as they were
// published (backend/digest_sections.py says which, in what order), plus the viewer's own watchlist films playing that week.
export function DigestCard({ card, onOpenShowtime }) {
  const d = card.digest;
  const monday = new Date(`${d.week_of}T00:00`);
  const span = `${monday.toLocaleDateString(undefined, { month: "short", day: "numeric" })} – ${
    new Date(monday.getTime() + 6 * 864e5).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;
  const film = x => <button type="button" className="linkish" onClick={() => onOpenShowtime(x.showtime_id)}>{x.title}</button>;
  const line = (x, extra) => !x.showtime_id ? (                        // announced: a day, and no showing to open yet
    <li key={`film-${x.movie_id}`}><Link to={`/films/${x.movie_id}`}>{x.title}</Link> — {dayDate(`${x.start_time}T12:00`)} @ {x.theatre}</li>
  ) : (
    <li key={x.then ? `${x.showtime_id}-${x.then.showtime_id}` : x.showtime_id}>
      {film(x)}{x.then && <>, then {film(x.then)}</>}
      {" "}— {formatWhen(x.start_time)}{x.then && ` and ${time(x.then.start_time)}`} @ {x.theatre}
      {x.format_label && !x.then && !extra?.includes(x.format_label) && ` · ${x.format_label}`}{extra && ` · ${extra}`}
    </li>
  );
  return (
    <article className="feed-card feed-recap feed-digest">
      <CardHead at={card.at}>This week at the movies · {span}</CardHead>
      {d.yours.length > 0 && (
        <section>
          <h4 className="feed-digest-head">On your watchlist</h4>
          <ul className="recap-lines">
            {d.yours.map(x => line(x, x.count > 1 ? `${x.count} showings` : null))}
            {d.yours_more > 0 && <li><Link className="ui-section-link" to="/me#me-lists">+{d.yours_more} more on your watchlist</Link></li>}
          </ul>
        </section>
      )}
      {d.plans.length > 0 && (
        <section>
          <h4 className="feed-digest-head">Make plans (nobody's going yet)</h4>
          <ul className="recap-lines">{d.plans.map(x => line(x, `${x.wanted} members want to see it`))}</ul>
        </section>
      )}
      {d.sections.map(s => (
        <section key={s.key}>
          <h4 className="feed-digest-head">{s.path && s.here !== false ? <Link className="ui-section-link" to={s.path}>{s.title}<span aria-hidden="true"> →</span></Link> : s.title}</h4>
          <ul className="recap-lines">
            {s.rows.map(x => line(x, x.note))}
            {s.path && (s.more > 0 || s.here === false) && <li><Link className="ui-section-link" to={s.path}>{s.more > 0 ? `+${s.more} more` : s.see}</Link></li>}
          </ul>
        </section>
      ))}
      {(d.polls?.length > 0 || d.new_on_calendar?.length > 0) && (
        <ul className="recap-lines">
          {d.polls.map(p => <li key={p.id}><Link to={`/polls/${p.id}`}>{p.title}</Link> is open</li>)}
          {d.new_on_calendar.length > 0 && (
            <li>New on the calendar: {d.new_on_calendar.map(n => `${n.theatre} +${n.showtimes}`).join(" · ")}</li>
          )}
        </ul>
      )}
      {!d.plans.length && !d.sections.length && !d.yours.length && <p className="feed-activity">A quiet week. Nothing stood out.</p>}
      <p className="feed-digest-all"><Link className="ui-section-link" to="/">Everything on Discover<span aria-hidden="true"> →</span></Link> <Link className="ui-section-link" to="/calendar">The calendar<span aria-hidden="true"> →</span></Link></p>
    </article>
  );
}

const seenKey = g => `cinemaclub_feed_seen_${g}`;
function readSeen(g) { try { return localStorage.getItem(seenKey(g)); } catch { return null; } }
function writeSeen(g, iso) { try { localStorage.setItem(seenKey(g), iso); } catch { /* private mode */ } }

// The club's recent activity: the Feed page (R10c: `filter` one kind,
// `divider` "new since your last visit", `endless` scrolling), and the bell's Club tab.
export default function Feed({ user, apiBase, groupId, filter = null, divider = false, endless = false }) {
  const navigate = useNavigate();
  const shell = useShell();
  const readOnly = !!groupId && !!shell && !shell.canParticipate;      // read-only in this club: follow along, don't post
  const [cards, setCards] = useState([]);
  const [nextOffset, setNextOffset] = useState(null);
  const [days, setDays] = useState(90);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [expanded, setExpanded] = useState(null);     // one open discussion at a time
  const [selected, setSelected] = useState(null);     // showtimes for the drawer
  const [allowance, setAllowance] = useState(null);   // this week's kernels to give / take
  const [lastSeen] = useState(() => (divider ? readSeen(groupId) : null));   // as of this visit
  const [loadingMore, setLoadingMore] = useState(false);
  const sentinel = useRef(null);
  const loadedRef = useRef(0);
  const groupRef = useRef(groupId);   // responses for a group we've left are dropped
  groupRef.current = groupId;

  const fetchPage = useCallback(async (offset) => {
    return getJson(`${apiBase}/api/feed?group_id=${groupId}&offset=${offset}${filter ? `&type=${filter}` : ""}`);
  }, [apiBase, groupId, filter]);

  // (Re)load everything currently shown, so updates land in place.
  const reload = useCallback(async () => {
    const forGroup = groupId;
    try {
      const pages = Math.max(1, Math.ceil(loadedRef.current / 20));
      const results = await Promise.all(Array.from({ length: pages }, (_, i) => fetchPage(i * 20)));
      if (forGroup !== groupRef.current) return;
      const seen = new Set();
      const all = results.flatMap(p => p.cards).filter(c => !seen.has(c.key) && seen.add(c.key));
      setCards(all);
      loadedRef.current = all.length;
      setNextOffset(results[results.length - 1].next_offset);
      setDays(results[0].days);
      setAllowance(results[0].allowance || null);
      if (divider && all[0] && (!readSeen(groupId) || all[0].at > readSeen(groupId))) writeSeen(groupId, all[0].at);
      setError(false);
    } catch {
      if (forGroup === groupRef.current) setError(true);
    } finally {
      if (forGroup === groupRef.current) setLoading(false);
    }
  }, [fetchPage, groupId]);

  useEffect(() => {
    loadedRef.current = 0;
    setCards([]);
    setExpanded(null);
    setError(false);
    setLoading(true);
    reload();
  }, [reload]);

  // Catch up when coming back to the tab.
  useEffect(() => {
    const onVisible = () => { if (!document.hidden) reload(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [reload]);

  async function loadMore() {
    if (loadingMore) return;
    const forGroup = groupId;
    setError(false);
    setLoadingMore(true);
    try {
      const page = await fetchPage(nextOffset);
      if (forGroup !== groupRef.current) return;
      setCards(prev => {
        const have = new Set(prev.map(c => c.key));
        const all = [...prev, ...page.cards.filter(c => !have.has(c.key))];
        loadedRef.current = all.length;
        return all;
      });
      setNextOffset(page.next_offset);
    } catch {
      setError(true);
    } finally {
      setLoadingMore(false);
    }
  }

  // Endless scrolling: the next page loads as the end comes into view. Not after
  // a failure: that waits for a tap, or it would ask again without end.
  const more = useRef(loadMore);
  more.current = loadMore;
  useEffect(() => {
    if (!endless || error || loadingMore || nextOffset == null || !sentinel.current || typeof IntersectionObserver === "undefined") return undefined;
    const io = new IntersectionObserver(entries => { if (entries[0].isIntersecting) more.current(); }, { rootMargin: "400px" });
    io.observe(sentinel.current);
    return () => io.disconnect();
  }, [endless, error, loadingMore, nextOffset]);

  function toggleDiscussion(key) {
    // Closing a discussion refreshes its preview (new comments, counts).
    if (expanded === key) reload();
    setExpanded(expanded === key ? null : key);
  }

  const patchShowtime = useCallback((id, patch) => {
    setCards(prev => prev.map(c => (c.showtime?.id === id ? { ...c, showtime: { ...c.showtime, ...patch } } : c)));
    setSelected(prev => (prev ? prev.map(s => (s.id === id ? { ...s, ...patch } : s)) : prev));
  }, []);

  const [openShowtime, trouble] = useOpenShowtime({ apiBase, groupId, onOpen: s => setSelected([s]) });

  // Both throw when the server says no: the ticket says why.
  async function handleRsvp(showtimeId, status) {
    patchShowtime(showtimeId, await rsvp(apiBase, showtimeId, status, groupId));
    reload();
  }

  async function handleAttendance(showtimeId, status) {
    await attend(apiBase, showtimeId, status);
    patchShowtime(showtimeId, { user_attendance: status });
    reload();
  }

  // Give (+1) or take (−1) a kernel; returns an error message, or null.
  async function toss(showtimeId, userId, delta) {
    let d;
    try {
      d = await send(`${apiBase}/api/kernels/toss`, "POST", { group_id: groupId, showtime_id: showtimeId, user_id: userId, delta });
    } catch (e) {
      return e.data?.error || "Couldn't do that. Try again in a bit.";
    }
    setAllowance(d.allowance);
    changed("kernels");                     // the kernel widgets and boards catch up
    setCards(prev => prev.map(c => (c.showtime?.id !== showtimeId ? c : {
      ...c, kernels: { ...c.kernels, people: c.kernels.people.map(p => (p.user.id === userId ? { ...p, mine: d.mine, net: d.net } : p)) },
    })));
    return null;
  }

  function renderCard(card) {
    const common = { card, viewerId: user.id };
    switch (card.type) {
      case "screening":
        return (
          <ScreeningCard
            key={card.key}
            {...common}
            groupId={groupId}
            apiBase={apiBase}
            expanded={expanded === card.key}
            onToggle={() => toggleDiscussion(card.key)}
            onOpen={() => setSelected([card.showtime])}
            onReactions={reactions => patchShowtime(card.showtime.id, { reactions })}
            allowance={allowance}
            onToss={toss}
            readOnly={readOnly}
          />
        );
      case "watchlist":
        return <WatchlistCard key={card.key} {...common} onOpenShowtime={openShowtime} />;
      case "films":
        return <FilmsCard key={card.key} {...common} />;
      case "poll":
        return <PollCard key={card.key} {...common} onOpenPoll={() => navigate(`/polls/${card.poll.id}`)} />;
      case "challenge":
        return <ChallengeFeedCard key={card.key} card={card} onOpen={() => navigate(`/challenges/${card.challenge.id}`)} />;
      case "tournament":
        return <TournamentFeedCard key={card.key} card={card} onOpen={() => navigate(`/tournaments/${card.tournament.id}`)} />;
      case "joined":
        return <JoinedCard key={card.key} {...common} />;
      case "recap":
        return <RecapCard key={card.key} {...common} onOpenShowtime={openShowtime} />;
      case "bingo":
        return <BingoFeedCard key={card.key} {...common} />;
      case "digest":
        return <DigestCard key={card.key} {...common} onOpenShowtime={openShowtime} />;
      default:
        return null;
    }
  }

  return (
    <div className="feed-page">

      <div className="feed-main">
        {((loading && !cards.length) || error) && (
          <CardState what="the feed" error={error} onRetry={cards.length && nextOffset != null ? loadMore : reload} />
        )}
        {!loading && !error && !cards.length && (filter ? (
          <div className="feed-empty"><p>Nothing like that in the last {days} days.</p></div>
        ) : (
          <div className="feed-empty">
            <p>Nothing here yet. RSVP to a screening, add films to your watchlist, or start a discussion and it'll show up here.</p>
            <button type="button" className="btn btn-sm" onClick={() => navigate("/")}>Find something to see</button>
          </div>
        ))}

        {cards.map((card, i, shown) => (
          divider && lastSeen && i > 0 && card.at <= lastSeen && shown[i - 1].at > lastSeen ? (
            <div key={card.key} className="feed-seen-group">
              <div className="feed-divider" role="separator">New since your last visit ↑</div>
              {renderCard(card)}
            </div>
          ) : renderCard(card)
        ))}

        {nextOffset != null && (
          <button type="button" ref={sentinel} className="btn feed-more" onClick={loadMore} disabled={loadingMore}>
            {loadingMore ? "Loading…" : "Load more"}
          </button>
        )}
        {nextOffset == null && cards.length > 0 && (
          <div className="feed-end">That's everything from the last {days} days.</div>
        )}
      </div>

      {selected && (
        <ShowtimeDrawer
          showtimes={selected}
          user={user}
          groupId={groupId}
          apiBase={apiBase}
          onClose={() => setSelected(null)}
          onRsvp={handleRsvp}
          onAttendance={handleAttendance}
        />
      )}
      {trouble}

    </div>
  );
}
