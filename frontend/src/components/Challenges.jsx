import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { changed, send, useJson } from "../api";
import ActionError from "../ui/ActionError";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import NumberInput from "../ui/NumberInput";
import Sheet, { SheetTitle } from "../ui/Sheet";
import ToggleChip from "../ui/ToggleChip";
import Loading, { LoadError } from "../ui/Loading";
import { Segmented } from "../ui/TicketRow";
import Select from "../ui/Select";
import { MetaRow } from "../ui/Facts";
import { useShell } from "../shell/AppShell";
import { AnnounceChoice, useAnnounce } from "./Announce";
import Closest from "./Closest";
import { count } from "../names";
import { untilText } from "./PollList";
import { ChallengeStats, ScoutPicks } from "./ChallengeScout";
import { NewTournament, TournamentCard } from "./Tournaments";
import "../pages/Challenges.css";

// Challenges (challenges.py): members play the same set of games against each
// other, kernels on the line, others back a player. Play's Challenges arena
// (stats, who to challenge — components/ChallengeScout.jsx — then yours, the
// club's and tournaments: components/Tournaments.jsx) and the "new
// challenge" sheet live here; each challenge has its own page
// (pages/ChallengePage.jsx); the Feed shows club-visible ones as cards.

export const STATUS_WORDS = { invited: "invited", accepted: "in", finished: "played", forfeit: "didn't play",
                              declined: "declined", expired: "never answered" };
const CHALLENGE_STATUS = { open: "Open", done: "Decided", cancelled: "Called off" };
export const challengeStatus = c => (c.declined ? "Declined" : CHALLENGE_STATUS[c.status]);
export const signed = n => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n)}`;
export const stakesLine = c => (c.stake ? `${c.stake} 🍿 each, pot ${c.pot} 🍿` : "For bragging rights");
export const lengthLine = c => (c.gauntlet ? count(c.rounds.length, "game") : c.questions ? count(c.questions, c.kind === "connect" ? "pair" : "question") : "one run");
// How long there is to answer, for the games (their kinds) in it.
export const clockLine = kinds => (kinds.every(k => k === "connect") ? "Two minutes a pair." : `30 seconds a question${kinds.includes("connect") ? ", two minutes for a pair of films to connect" : ""}.`);
export const netClass = n => `ch-net ${n > 0 ? "up" : n < 0 ? "down" : ""}`;

// The one thing to do with it now.
function nextStep(c) {
  const y = c.you;
  if (y.can_accept) return { label: "Accept or decline", gold: true };
  if (y.can_play) return { label: "Play", gold: true };
  if (y.can_join) return { label: "Take a seat" };
  if (y.can_back) return { label: "Back a player" };
  return { label: c.status === "done" ? "See results" : "Watch" };
}

// A challenge in a list (Play) or the Feed: its games, who's in, what's on the line.
export function ChallengeCard({ c, onOpen }) {
  const step = nextStep(c);
  const shown = c.players.filter(p => !["declined", "expired"].includes(p.status));
  return (
    <article className={`ch-card status-${c.status}`}>
      <button type="button" className="ch-card-main" onClick={onOpen}>
        <span className={`ui-badge ${{ open: "go", done: "gold" }[c.status] || ""}`}>{challengeStatus(c)}</span>
        <span className="ch-card-title">
          {c.tournament && `${c.tournament.match}: `}{c.gauntlet ? c.games_line : c.label}
        </span>
        <MetaRow label="About it" items={[
          { text: c.tournament ? `${c.tournament.title} tournament` : `from ${c.created_by.name}` },
          { text: lengthLine(c) },
          !c.tournament && { text: stakesLine(c) },
          c.status === "open" && { text: `closes ${untilText(c.closes_at)}`, strong: true },
          c.backing.count > 0 && { text: `${c.backing.total} 🍿 backing` },
        ]} />
        <span className="ch-people">
          {shown.map(p => (
            <span key={p.user.id} className={`ch-person${p.winner ? " winner" : ""}`} title={`${p.user.name}: ${STATUS_WORDS[p.status]}`}>
              <Avatar user={p.user} size={22} />
              <span>{p.user.name}</span>
              {p.winner && <Icon name="tournament" size={16} label="won" />}
              {p.status === "finished" ? p.score == null && <Icon name="check" size={14} label="played" />
                : p.status !== "accepted" && <small>{STATUS_WORDS[p.status]}</small>}
              {p.score != null && <strong>{c.gauntlet && p.rounds_won != null ? `${p.rounds_won}g` : p.score}</strong>}
            </span>
          ))}
        </span>
      </button>
      <button type="button" className={`btn btn-sm${step.gold ? " btn-primary" : ""}`} onClick={onOpen}>{step.label}</button>
    </article>
  );
}

export const STAKES = [0, 1, 2, 3, 5, 10, 15, 20, 25, 50];
export const REVEALS = [{ status: "sealed", label: "Sealed till the end" }, { status: "live", label: "Live" }];
export const SEEN = [{ status: "club", label: "The club" }, { status: "players", label: "Just the players" }];
const MODES = [{ status: "one", label: "One game" }, { status: "gauntlet", label: "Gauntlet" }];
const RANDOM = { kind: "random", label: "Random" };
const BETS = [1, 2, 3, 5, 10];

// The game picker: each of the club's games, or Random.
function GamePick({ games, value, onChange, label }) {
  return <Select label={label} value={value} onChange={onChange}
                 options={[RANDOM, ...games].map(g => ({ value: g.kind, label: g.label }))} />;
}

// The games: one, or a gauntlet of several (each picked or random), and the
// questions in each. `set` is {kinds, questions}; `playing` how many are in play.
export function useGameSet(first = "random") {
  const [mode, setMode] = useState("one");
  const [kinds, setKinds] = useState([first, "random", "random"]);
  const [questions, setQuestions] = useState(5);
  const playing = mode === "one" ? 1 : kinds.length;
  return { mode, setMode, kinds, setKinds, questions, setQuestions, playing,
           rounds: kinds.slice(0, playing).map(kind => ({ kind, questions })) };
}

export function GameSet({ set, settings, note }) {
  const { mode, setMode, kinds, setKinds, questions, setQuestions, playing } = set;
  const setKind = (i, k) => setKinds(ks => ks.map((x, j) => (j === i ? k : x)));
  const games = n => setKinds(ks => Array.from({ length: n }, (_, i) => ks[i] || "random"));
  return (
    <>
      <span className="share-label">Games</span>
      <Segmented label="Games" options={MODES} value={mode} onChange={v => v && setMode(v)} />
      {mode === "one" ? (
        <GamePick games={settings.games} value={kinds[0]} onChange={k => setKind(0, k)} label="Game" />
      ) : (
        <div className="ch-gauntlet">
          <label className="share-label" htmlFor="ch-count">How many games</label>
          <NumberInput id="ch-count" min={2} max={settings.max_rounds} value={kinds.length} onChange={games} />
          {kinds.map((k, i) => <GamePick key={i} games={settings.games} value={k} onChange={v => setKind(i, v)} label={`Game ${i + 1}`} />)}
          <button type="button" className="share-link" onClick={() => setKinds(ks => ks.map(() => "random"))}>Make them all random</button>
          <p className="ui-hint">Each game's top scorer wins it; most games won takes the gauntlet (then kernels scored, then speed).</p>
        </div>
      )}
      <label className="share-label" htmlFor="ch-questions">Questions in {playing > 1 ? "each game" : "the game"}</label>
      <NumberInput id="ch-questions" min={settings.questions[0]} max={settings.questions[1]} value={questions} onChange={setQuestions} />
      <p className="ui-hint">
        {kinds.slice(0, playing).includes("connect") && "Connect two films has three pairs at most: the fewest people wins, then the fastest. "}
        Higher or lower is always one run: a miss ends it. {clockLine(kinds.slice(0, playing))}{note ? ` ${note}` : ""}
      </p>
    </>
  );
}

// Members of the club to pick from (not you), as toggle chips. `friends`: the people in a lobby instead (pages/FriendsPlay.jsx).
export function PeoplePick({ apiBase, viewerId, picked, onToggle, friends }) {
  const shell = useShell();
  const slug = !friends && shell?.group?.slug;
  const { data: members } = useJson(slug ? `${apiBase}/api/groups/${slug}/members` : null);
  const people = friends || members?.filter(m => m.status === "active" && m.user).map(m => m.user);
  const others = (people || []).filter(u => u.id !== viewerId);
  if (friends && !others.length) return <p className="ui-hint">Nobody's come by one of your links yet. Leave seats open and send the link.</p>;
  return people ? (
    <div className="ch-who">
      {others.map(u => (
        <ToggleChip key={u.id} on={picked.includes(u.id)} onClick={() => onToggle(u.id)}>
          <Avatar user={u} size={18} /> {u.name}
        </ToggleChip>
      ))}
    </div>
  ) : <Loading compact />;
}

// Who can take an open seat: on the form, and on the thing itself (`x`: a challenge or a tournament).
export const seatsFor = friends => (friends ? "anyone with the link can take one" : "anyone in the club can take one");
export const whoSits = x => (x.lobby ? "Anyone with the link can take one." : x.stake || !x.link ? "Anyone in the club can take one."
  : "Anyone in the club, or with its link, can take one.");

// Backing a player (a challenge) or an entrant to win it all (a tournament):
// who, how much, and what you've put on so far.
export function Backing({ backing, players, available, busy, onBack, openUntil }) {
  const [who, setWho] = useState(null);
  const [amount, setAmount] = useState(2);
  const bets = BETS.filter(n => n <= Math.min(backing.max, available ?? 0));
  const mine = backing.mine;
  const name = id => players.find(p => p.user.id === id)?.user.name;
  return (
    <>
      {mine && (
        <p>You backed <strong>{name(mine.backing_id)}</strong> with {mine.amount} 🍿
          {mine.net != null && <> · <span className={netClass(mine.net)}>{signed(mine.net)} 🍿</span></>}</p>
      )}
      {onBack && (bets.length ? <>
        <Segmented label="Who wins?" options={players.map(p => ({ status: String(p.user.id), label: p.user.name }))}
                   value={who} onChange={setWho} />
        <Segmented label="How much" options={bets.map(n => ({ status: String(n), label: `${n} 🍿` }))}
                   value={String(Math.min(amount, bets[bets.length - 1]))} onChange={v => v && setAmount(Number(v))} />
        <button className="btn btn-sm btn-primary" disabled={busy || !who}
                onClick={() => onBack(Number(who), Math.min(amount, bets[bets.length - 1]))}>Back them</button>
        <p className="ui-hint">If they win, everyone who backed them splits the backing pot by what they put in. If nobody backed the winner, it all comes back.{openUntil ? ` Open ${openUntil}.` : ""}</p>
      </> : <p className="ui-hint">You don't have kernels free to back anyone right now.</p>)}
    </>
  );
}

// "Challenge someone": the games (one, or a gauntlet — each picked or
// random, 1–10 questions each), who, open seats, the stake, the deadline,
// sealed or live scores, who sees it, and — the creator's call on the spot —
// whether it's posted in the club's Discord. `preset` ({opponent, kind,
// stake}) comes from a scouting pick.
// `friends`: it's in a lobby, with these people: whoever has the link sees it, and there's no channel to post it in.
export function NewChallenge({ apiBase, groupId, settings, viewerId, rematchOf, preset, friends, onClose, onMade }) {
  const set = useGameSet(preset?.kind || "random");
  const announce = useAnnounce();
  const [opponents, setOpponents] = useState(preset?.opponent ? [preset.opponent] : []);
  const [seats, setSeats] = useState(friends ? 1 : 0);
  const [stake, setStake] = useState(Math.min(preset?.stake ?? 3, settings.max_stake, settings.available));
  const [deadline, setDeadline] = useState("tonight");
  const [reveal, setReveal] = useState("sealed");
  const [seen, setSeen] = useState("club");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const stakes = STAKES.filter(n => n <= settings.max_stake);
  const players = 1 + opponents.length + seats;
  const toggle = id => setOpponents(o => (o.includes(id) ? o.filter(x => x !== id) : o.length + seats < settings.max_players - 1 ? [...o, id] : o));

  async function create() {
    setBusy(true);
    setError("");
    try {
      const made = await send(`${apiBase}/api/challenges`, "POST", {
        group_id: groupId, rounds: set.rounds, opponents, seats, stake, deadline, reveal, visibility: seen,
        ...(announce.canAnnounce && seen === "club" && !friends ? { announce: announce.post } : {}),
      });
      changed("kernels");                      // a stake is on the line now
      onMade(made);
    } catch (e) { setError(e.data?.error || "Couldn't start that. Try again."); }
    finally { setBusy(false); }
  }

  return (
    <Sheet label="New challenge" onClose={onClose} className="share-sheet ch-sheet">
      <div className="share-sheet-body">
        <SheetTitle>{rematchOf ? "Rematch" : "New challenge"}</SheetTitle>
        <GameSet set={set} settings={settings} />

        <span className="share-label">Who</span>
        <PeoplePick apiBase={apiBase} viewerId={viewerId} picked={opponents} onToggle={toggle} friends={friends} />
        <label className="share-label" htmlFor="ch-seats">Open seats ({seatsFor(friends)})</label>
        <NumberInput id="ch-seats" min={0} max={Math.min(settings.max_seats, settings.max_players - 1 - opponents.length)} value={seats} onChange={setSeats} />

        <span className="share-label">Stake (each player, into the pot)</span>
        <Segmented label="Stake" options={stakes.map(n => ({ status: String(n), label: n ? `${n} 🍿` : "None" }))}
                   value={String(stake)} onChange={v => v != null && setStake(Number(v))} />
        <p className="ui-hint">
          {stake > settings.available ? `You have ${settings.available} 🍿 to put in.` : stake ? `Pot: ${stake * players} 🍿 if everyone's in.` : "Just for bragging rights."}
        </p>
        <span className="share-label">Closes</span>
        <Segmented label="Closes" options={Object.entries(settings.deadlines).map(([status, label]) => ({ status, label }))}
                   value={deadline} onChange={v => v && setDeadline(v)} />
        <span className="share-label">Scores</span>
        <Segmented label="Scores" options={REVEALS} value={reveal} onChange={v => v && setReveal(v)} />
        <p className="ui-hint">{reveal === "live" ? "Each score shows as that player finishes." : "Nobody sees a score until everyone has played."}</p>
        {!friends && <>
          <span className="share-label">Who sees it</span>
          <Segmented label="Who sees it" options={SEEN} value={seen} onChange={v => v && setSeen(v)} />
          <p className="ui-hint">{seen === "club" ? `On Play and the Feed${settings.backing ? "; members can back a player" : ""}.` : "Only the players."}</p>
          {seen === "club" && <AnnounceChoice announce={announce} />}
        </>}
        <ActionError>{error}</ActionError>
        <div className="share-sheet-foot">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy || (!opponents.length && !seats) || stake > settings.available} onClick={create}>
            {busy ? "Starting…" : friends ? "Start it" : "Send the challenge"}
          </button>
        </div>
      </div>
    </Sheet>
  );
}

// Play → Challenges, first on the page: your record and the club's, who you
// should challenge (with a roast), then what's waiting for you, what's live,
// tournaments, and what's been decided.
export default function ChallengesSection({ apiBase, groupId, viewerId, canRun }) {
  const navigate = useNavigate();
  const { data, error, reload } = useJson(groupId ? `${apiBase}/api/challenges?group_id=${groupId}` : null, { refreshOn: "kernels" });
  const cups = useJson(groupId && data ? `${apiBase}/api/tournaments?group_id=${groupId}` : null, { refreshOn: "kernels" }).data;
  const [making, setMaking] = useState(null);           // {} or a scouting pick's preset
  const [cup, setCup] = useState(false);
  const lists = useMemo(() => {
    const all = data?.challenges || [];
    const ts = cups?.tournaments || [];
    const yours = all.filter(c => c.status === "open" && (c.you.can_accept || c.you.can_play));
    const myCups = ts.filter(t => t.you.can_accept || t.you.match);
    return [["Waiting for you", yours, myCups],
            ["Live in the club", all.filter(c => c.status === "open" && !yours.includes(c)),
             ts.filter(t => ["open", "running"].includes(t.status) && !myCups.includes(t))],
            ["Decided", all.filter(c => c.status !== "open"), ts.filter(t => ["done", "cancelled"].includes(t.status))]];
  }, [data, cups]);
  if (!data) return error ? <LoadError what="challenges" onRetry={reload} /> : <Loading context="games" compact />;
  const open = c => navigate(`/challenges/${c.id}`);
  const shown = (data.enabled ? lists : lists.slice(0, 2)).filter(([, l, t]) => l.length > 0 || t.length > 0);      // off: what had begun can still be finished
  const cards = shown.map(([title, list, ts]) => (
    <div key={title}>
      <h3 className="pv-past-title">{title}</h3>
      <div className="pv-cards">
        {ts.map(t => <TournamentCard key={`t${t.id}`} t={t} marked onOpen={() => navigate(`/tournaments/${t.id}`)} />)}
        {list.map(c => <ChallengeCard key={c.id} c={c} onOpen={() => open(c)} />)}
      </div>
    </div>
  ));
  if (!data.enabled) {
    return (
      <>
        <p className="ui-note">
          {shown.length ? "Challenges are off now. The ones that had started can still be finished." : canRun ? "Challenges are off." : "Challenges aren't on in this club yet."}
          {canRun && <> <Link to="/club?tab=settings&page=games">Turn them on in Club settings</Link></>}
        </p>
        <Closest apiBase={apiBase} groupId={groupId} />
        {cards}
      </>
    );
  }
  return (
    <>
      <div className="ch-head">
        <button type="button" className="btn btn-primary" onClick={() => setMaking({})} disabled={!data.games.length}>Challenge someone</button>
        <button type="button" className="btn" onClick={() => setCup(true)} disabled={!data.games.length || !cups}>Start a tournament</button>
        <span className="ui-hint">You have {data.available} 🍿 to put in{data.on_the_line ? `, and ${data.on_the_line} 🍿 on the line` : ""}.</span>
      </div>
      <Closest apiBase={apiBase} groupId={groupId} />
      <ChallengeStats apiBase={apiBase} groupId={groupId}>
        {scout => <ScoutPicks apiBase={apiBase} groupId={groupId} picks={scout.picks}
                              onChallenge={p => setMaking({ opponent: p.user.id, kind: p.suggest.kind, stake: p.suggest.stake })} />}
      </ChallengeStats>
      {!shown.length && <p className="pv-empty">No challenges yet. Start one!</p>}
      {cards}
      {making && <NewChallenge apiBase={apiBase} groupId={groupId} settings={data} viewerId={viewerId} preset={making}
                               onClose={() => setMaking(null)} onMade={c => navigate(`/challenges/${c.id}`)} />}
      {cup && cups && <NewTournament apiBase={apiBase} groupId={groupId} settings={data} options={cups} viewerId={viewerId}
                                     onClose={() => setCup(false)} onMade={t => navigate(`/tournaments/${t.id}`)} />}
    </>
  );
}
