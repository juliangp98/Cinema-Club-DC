import { useState } from "react";
import { Link } from "react-router-dom";
import { rsvp, useJson } from "../api";
import { longWeekday, monthName, shortTime } from "../dates";
import { count, people } from "../names";
import ActionError, { useAction } from "../ui/ActionError";
import Avatar, { initialsStyle } from "../ui/Avatar";
import { CardState } from "../ui/Loading";
import { SectionTitle } from "../ui/PageHeader";
import PaperTicket, { filmTicket } from "../ui/PaperTicket";
import PersonLink from "../ui/PersonLink";
import Poster from "../ui/Poster";
import Select from "../ui/Select";
import Sheet, { SheetTitle } from "../ui/Sheet";
import StatStub from "../ui/StatStub";
import { StatShare } from "../ui/DiscordShare";
import TheatreMap from "../ui/TheatreMap";
import { past } from "./MapCard";

// The Club page's front: tonight's plan, the map, the month so far and the
// latest films, all from one answer (/api/groups/<id>/home).
export default function ClubHome({ group, apiBase, user, canParticipate, openShowtime }) {
  const { data, error, reload } = useJson(`${apiBase}/api/groups/${group.id}/home`, { refreshOn: "kernels" });
  const [card, setCard] = useState(false);
  if (!data) return <CardState what="the club" error={error} onRetry={reload} />;
  return (
    <div className="club-home">
      <div className="club-front">
        <Tonight plan={data.tonight} {...{ apiBase, user, canParticipate, openShowtime }} groupId={group.id} />
        <Link className="club-map" to="/theatres">
          <TheatreMap map={data.map} />
          <span className="club-map-text"><strong className="deco">Our theatres</strong><span>{mapNews(data.map, user.id)}</span></span>
        </Link>
      </div>
      <section className="club-month">
        <SectionTitle link={{ onClick: () => setCard(true), label: "See the card" }}>{data.month.title} so far</SectionTitle>
        <Month month={data.month} wanted={data.wanted} me={user.id} />
        {data.month.tidbits?.length > 0 && <ul className="ticket-list stat-stubs" aria-label="What stood out">
          {data.month.tidbits.map(s => <StatStub key={s.name} stat={s} action={s.share && <StatShare stat={s} apiBase={apiBase} groupId={group.id} me={user.id} />} />)}
        </ul>}
      </section>
      <section className="club-latest">
        <SectionTitle link={{ to: "/feed", label: "See the full feed →" }}>Latest stubs</SectionTitle>
        {data.latest.length ? (
          <ul className="club-stubs">
            {data.latest.map(f => (
              <PaperTicket as="li" key={f.key} {...filmTicket({ ...f, seen_on: f.at })}>
                <span className="paper-with">{people(f.people, user.id, { you: "You" })}</span>
              </PaperTicket>
            ))}
          </ul>
        ) : <p className="pv-empty">No films yet. <Link to="/me?tab=stubs">Add one you've seen</Link>, or check in after a screening.</p>}
      </section>
      {card && <CardSheet group={group} apiBase={apiBase} now={data.month.period} years={data.map.years} onClose={() => setCard(false)} />}
    </div>
  );
}

// "Ben just took AFI Silver from Ana", or how the year's going.
function mapNews(map, me) {
  const { taken, people: who, theatres } = map;
  const name = id => (id === me ? "You" : who[id]?.name);
  if (taken && who[taken.by]) {
    const at = theatres.find(t => t.slug === taken.theatre)?.label;
    const from = who[taken.from] && (taken.from === me ? "you" : name(taken.from));
    if (at) return from ? `${name(taken.by)} just took ${at} from ${from}` : `${name(taken.by)} just took the keys to ${at}`;
  }
  const visits = theatres.reduce((n, t) => n + t.visits, 0);
  return visits ? `${count(visits, "visit")} ${past(map) ? `in ${map.year}` : "this year"}` : "Nobody's been out yet this year";
}

function Tonight({ plan, apiBase, groupId, user, canParticipate, openShowtime }) {
  const [error, run] = useAction();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(null);             // the plan you've just joined, till the page has caught up
  if (!plan) {
    return (
      <div className="club-tonight ui-panel empty">
        <p className="club-tonight-when">This week</p>
        <p className="club-tonight-title">Nothing planned</p>
        <p className="ui-hint">Say you're Going to something and it shows here, so others can join you.</p>
        <Link className="btn btn-sm btn-primary" to="/browse?when=week">See what's on</Link>
      </div>
    );
  }
  const { movie, theatre, going, you } = plan;
  async function join() {
    setBusy(true);
    const s = await run(() => rsvp(apiBase, plan.showtime_id, "going", groupId), "Couldn't save your RSVP. Try again.");
    setBusy(false);
    if (s) setSaved(plan);
    if (s?.discord?.prompt || s?.attendance_prompt) openShowtime(s);       // something to ask you, once: the ticket asks it
  }
  const only = going.length === 1 && going[0].id !== user.id;
  return (
    <div className="club-tonight ui-panel">
      <Poster movie={movie} className="club-tonight-poster" wide={104} />
      <div className="club-tonight-text">
        <p className="club-tonight-when">{plan.tonight ? "Tonight" : longWeekday(plan.start_time)} at {shortTime(plan.start_time)}</p>
        <button type="button" className="club-tonight-title" onClick={() => openShowtime(plan.showtime_id)}>{movie.title}</button>
        <p className="ui-hint">{theatre.name}{plan.format_label ? `, ${plan.format_label}` : ""}</p>
        <div className="club-tonight-going">
          <span className="faces" aria-hidden="true">{going.slice(0, 4).map(u => <Avatar key={u.id} user={u} size={32} />)}</span>
          <span>{people(going, user.id, { most: 3, you: "You" })} {only ? "is" : "are"} going</span>
          {canParticipate && (you === "going" || saved === plan
            ? <button type="button" className="btn btn-sm selected" onClick={() => openShowtime(plan.showtime_id)}>You're in</button>
            : <button type="button" className="btn btn-primary" disabled={busy} onClick={join}>I'm in</button>)}
        </div>
        <ActionError>{error}</ActionError>
      </div>
    </div>
  );
}

// Everyone's viewings this month as a bar each, then what stood out.
function Month({ month, wanted, me }) {
  const most = month.people[0]?.films || 1;
  const facts = [["Films", month.films ? `${month.films}${month.together ? `, ${month.together} together` : ""}` : "None yet"],
                 ...month.lines.filter(([what]) => what !== "Most films"),
                 ...(wanted ? [["Most wanted", <><Link to={`/films/${wanted.movie.id}`}>{wanted.movie.title}</Link>, on {count(wanted.wanters, "watchlist")}</>]] : [])];
  return (
    <div className="club-month-body">
      {month.people.length > 0 && (
        <div>
          <p className="ui-hint film-bars-what">Viewings: a film seen twice counts twice</p>
          <ol className="film-bars" aria-label={`Viewings in ${month.title}`}>
            {month.people.map(({ user: u, films }, i) => (
              <li key={u.id} className={u.id === me ? "me" : ""}>
                <PersonLink user={u} />
                <span className="film-bar" style={{ width: `${(100 * films) / most}%`, background: initialsStyle(u.avatar_color || "#dcb15c").background, "--i": i }} />
                <strong>{films}<span className="sr-only"> {films === 1 ? "viewing" : "viewings"}</span></strong>
              </li>
            ))}
          </ol>
        </div>
      )}
      <What facts={facts} />
    </div>
  );
}

const What = ({ facts }) => <dl className="club-facts">{facts.map(([what, which]) => <div key={what}><dt>{what}</dt><dd>{which}</dd></div>)}</dl>;

// A year's own part under its card: what's on it in words, and a line for everyone,
// by name (recaps.everyone). Nobody's told who saw the least.
function Year({ year, title }) {
  return (
    <>
      <SectionTitle>{title}</SectionTitle>
      <What facts={year.lines} />
      {year.everyone?.length > 0 && <>
        <SectionTitle>A line for everyone</SectionTitle>
        <ul className="year-lines">
          {year.everyone.map(({ user: u, line, film }) => (
            <li key={u.id}>
              <Avatar user={u} size={36} />
              <p><PersonLink user={u} /><span>{line}</span></p>
              {film && (film.id ? <Link to={`/films/${film.id}`} aria-label={film.title}><FilmPoster film={film} /></Link> : <FilmPoster film={film} />)}
            </li>
          ))}
        </ul>
      </>}
    </>
  );
}

const FilmPoster = ({ film }) => <Poster movie={{ title: film.title, poster_url: film.poster }} className="paper-poster" wide={44} />;

// The month's card (or any month's, or a year's), to look at and save. A year has more to it than its picture.
function CardSheet({ group, apiBase, now, years, onClose }) {
  const [period, setPeriod] = useState(now);
  const url = `${apiBase}/api/groups/${group.id}/recap`;
  const { data, error, reload } = useJson(`${url}?period=${period}`);
  const [year, month] = now.split("-").map(Number), first = years.at(-1);
  const months = Array.from({ length: 12 }, (_, i) => new Date(year, month - 1 - i, 1)).filter(d => d.getFullYear() >= first)
    .map(d => ({ value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`, label: `${monthName(d)}${d.getFullYear() === year ? "" : ` ${d.getFullYear()}`}` }));
  const whole = period.length === 4;
  const says = data && [`${data.title}, ${group.name}: ${count(data.films, "film")}${data.since ? ` since ${data.since}` : ""}, ${data.together} together.`,
                        ...data.people.map(p => `${p.user.name} ${p.films}.`), ...(whole ? ["The rest is under it."] : data.lines.map(l => `${l[0]}: ${l[1]}.`))].join(" ");
  const src = `${url}.png?period=${period}`;
  return (
    <Sheet label="The club's card" onClose={onClose} className="share-sheet">
      <div className="share-sheet-body club-card">
        <SheetTitle>The card</SheetTitle>
        <Select label="Which month or year" value={period} onChange={setPeriod}
                options={[...months, ...years.map(y => ({ value: String(y), label: `All of ${y}` }))]} />
        {!data ? <CardState what="this card" error={error} onRetry={reload} />
          : !data.films ? <p className="ui-hint">Nobody saw anything the club knows about then.</p> : (
            <>
              <img key={src} src={src} alt={says} width="1080" height="1350" />
              <a className="btn btn-primary" href={src} download={`${group.slug}-${period}.png`}>Save the picture</a>
              {whole && <Year year={data} title={now.startsWith(period) ? `${data.title} so far` : data.title} />}
            </>
          )}
      </div>
    </Sheet>
  );
}
