import { useState, useEffect, useRef } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { changed, getJson, send } from "../api";
import usePolling from "../usePolling";
import ActionError from "../ui/ActionError";
import PageHeader from "../ui/PageHeader";
import Avatar from "../ui/Avatar";
import Icon from "../ui/Icon";
import Place from "../ui/Place";
import Loading, { CardState, LoadError } from "../ui/Loading";
import PersonLink from "../ui/PersonLink";
import { Segmented } from "../ui/TicketRow";
import Select from "../ui/Select";
import Facts from "../ui/Facts";
import { PollDiscord } from "../ui/DiscordShare";
import { dayDateAt } from "../dates";
import { TYPE_LABELS, REVEAL_LABELS, POLL_STATUS as STATUS, untilText } from "../components/PollList";
import { LOCK, TIERS, rulesOf, rulesText, scoringLabel, worth } from "../components/pollRules";
import AnswerCard, { AnswerGrid, AnswerPic, AnswerWinner, answerLine, pictured } from "../ui/AnswerCard";
import { askFirst } from "../ui/ask";
import { RollUp, popUp } from "../ui/motion";
import SendLink from "../ui/SendLink";
import ShareResult from "../ui/ShareResult";
import WayIn from "../components/WayIn";
import { count as howMany } from "../names";
import "./Polls.css";

const LAYOUTS = [{ status: "one", label: "One at a time" }, { status: "all", label: "All" }];
const LAYOUT_KEY = "cinemaclub_ballot_layout";
const ORDINAL = n => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"}`;
const signed = n => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n)}`;

// What a right pick is worth here: the 1–10 slider, or Hunch / Likely / Lock.
function Stake({ cat, mode, rules, vote, locksLeft, onConfidence }) {
  if (!vote?.option_id || (mode !== "confidence" && mode !== "tiers")) return null;
  const at = vote.confidence || 1, n = worth(mode, rules, vote);
  return (
    <div className="pv-sure">
      {mode === "confidence" ? (
        <label className="pv-confidence">
          <span>Confidence</span>
          <input type="range" min="1" max="10" value={at} onChange={e => onConfidence(cat.id, e.target.value)} />
          <strong>{at} 🍿</strong>
        </label>
      ) : (
        <Segmented label={`How sure are you about ${cat.title}?`} value={at} onChange={v => v && onConfidence(cat.id, v)}
                   options={TIERS.map((name, i) => {
                     const none = i + 1 === LOCK && at !== LOCK && locksLeft === 0;
                     return { status: i + 1, label: `${name} · ${rules.points[i]}`, disabled: none,
                              title: none ? "You've used all your Locks. Change one to use it here." : undefined };
                   })} />
      )}
      <p className="ui-hint pv-stake">
        Right, +{n} 🍿. Wrong, {rules.wrong && n ? `−${n} 🍿` : "nothing lost"}.
        {mode === "tiers" && locksLeft !== null && ` ${locksLeft} Lock${locksLeft === 1 ? "" : "s"} left.`}
      </p>
    </div>
  );
}

// One category's choices: a single pick (and how sure you are of it), or a
// ranked top 3. When its answers have pictures (posters, photos) they're
// cards; plain text answers are a list. A live poll's decided category is
// locked: its answer, and how your pick did.
function Choices({ cat, mode, rules, vote, locksLeft, onPick, onRank, onConfidence, onRetry, status }) {
  const ranked = vote?.ranked || [];
  if (cat.locked) {
    const answer = cat.options.find(o => o.id === cat.correct_option_id);
    return (
      <div className="pv-choices">
        {answer && (
          <AnswerWinner option={answer}>
            The answer's in. {cat.your_kernels === undefined ? "No pick from you."
              : `${(cat.user_vote?.option_id === answer.id || cat.user_votes?.some(v => v.option_id === answer.id)) ? "You got it" : "You missed it"} (${signed(cat.your_kernels)} 🍿).`}
          </AnswerWinner>
        )}
      </div>
    );
  }
  const rankOf = opt => (mode === "ranked" ? ranked.indexOf(opt.id) + 1 : 0);
  const isOn = opt => (mode === "ranked" ? rankOf(opt) > 0 : vote?.option_id === opt.id);
  const tap = opt => (mode === "ranked" ? onRank(cat.id, opt.id) : onPick(cat.id, opt.id));
  return (
    <div className="pv-choices">
      {mode === "ranked" && <p className="ui-hint">Pick up to 3, in order. Tap again to remove.</p>}
      {pictured(cat.options) ? (
        <AnswerGrid label={cat.title}>
          {cat.options.map(opt => (
            <AnswerCard key={opt.id} option={opt} on={isOn(opt)} badge={mode === "ranked" ? `#${rankOf(opt)}` : <Icon name="check" size={16} />} onClick={() => tap(opt)} />
          ))}
        </AnswerGrid>
      ) : cat.options.map(opt => (
        <button key={opt.id} type="button" className={`pv-choice${isOn(opt) ? " on" : ""}`} aria-pressed={isOn(opt)} onClick={() => tap(opt)}>
          <span className="pv-choice-dot" aria-hidden="true" />
          <span className="pv-choice-text">{opt.text}{answerLine(opt.extra) && <span className="pv-choice-line">{answerLine(opt.extra)}</span>}</span>
          {isOn(opt) && (mode === "ranked" ? <span className="pv-rank">#{rankOf(opt)}</span> : <Icon name="check" size={16} className="pv-check" />)}
        </button>
      ))}
      <Stake cat={cat} mode={mode} rules={rules} vote={vote} locksLeft={locksLeft} onConfidence={onConfidence} />
      <span className={`pv-saved ${status || ""}`} aria-live="polite">
        {status === "saving" ? "Saving…" : status === "saved" ? "Saved" : ""}
        {status === "error" && <>Couldn't save. <button type="button" className="linkish" onClick={() => onRetry(cat.id)}>Try again</button></>}
      </span>
    </div>
  );
}

// The ballot (R6a): progress, one category at a time or all at once (your
// choice, remembered), results with bars and answers, and the leaderboard.
// Answers reach members all at once when the poll's finalized, or — a live
// poll — each as it's set. Organizers and admins get one Manage panel:
// voting, answers, finalizing, editing, Discord.
// Who came by the poll's link, for whoever runs it: somebody who shouldn't be in it goes, and their picks with them.
function Guests({ guests, onOut }) {
  const out = async g => {
    if (await askFirst(`Take ${g.name} out?`, { yes: "Take them out", danger: true, detail: "Their picks go too, and the link doesn't let them back in." })) onOut(g);
  };
  return (
    <details className="pv-guests">
      <summary>{howMany(guests.length, "guest")} came by the link</summary>
      <ul>{guests.map(g => (
        <li key={g.id}><Avatar user={g} size={22} /> <span className="pv-guests-name">{g.name}</span> <button type="button" className="linkish" onClick={() => out(g)}>Take out</button></li>
      ))}</ul>
    </details>
  );
}

export default function PollDetailPage(props) {
  const { pollId } = useParams();
  return <Poll key={pollId} pollId={pollId} {...props} />;
}

const answersIn = data => Object.fromEntries((data.categories || []).map(c => [c.id, c.correct_option_id || null]));
const savedAnswers = data => Object.fromEntries((data.categories || []).filter(c => c.saved_answer).map(c => [c.id, c.saved_answer]));

function Poll({ pollId, user, apiBase }) {
  const askedToVote = !!useLocation().state?.vote;     // from a button that said "Vote", "Continue" or "Change picks"
  const [poll, setPoll] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [tab, setTab] = useState("vote"); // 'vote' | 'results' | 'leaderboard'
  const [leaderboard, setLeaderboard] = useState(null);
  const [boardError, setBoardError] = useState(null);
  const [isAdmin, setIsAdmin] = useState(false);       // runs this poll: an organizer or admin, or whoever made it
  const [readOnly, setReadOnly] = useState(false);     // read-only members see polls but don't vote

  // Vote state: { [categoryId]: { option_id, confidence } | { ranked: [optionId] } }
  const [votes, setVotes] = useState({});
  // Per-category save status: { [categoryId]: 'saving' | 'saved' | 'error' }
  const [saveStatus, setSaveStatus] = useState({});
  const [voteError, setVoteError] = useState("");

  // Answers organizers have saved: { [categoryId]: optionId }
  const [winners, setWinners] = useState({});
  const [winnerSaveStatus, setWinnerSaveStatus] = useState({});
  const [scoring, setScoring] = useState(false);
  const [manageError, setManageError] = useState("");
  const canVote = poll?.status === "open" && !readOnly;

  useEffect(() => { fetchPoll(); }, []);
  usePolling(fetchPollQuiet, 10000, !!poll && poll.status !== "scored");      // voting's open, or answers are coming in
  // Voting closed while you were on the ballot.
  useEffect(() => { if (poll && !canVote && tab === "vote") setTab("results"); }, [poll, canVote, tab]);

  // The first look: your picks so far, and the ballot if there's more to pick.
  async function fetchPoll() {
    setLoadError(null);
    try {
      const [data, groups] = await Promise.all([
        getJson(`${apiBase}/api/polls/${pollId}`, { cache: false }),
        getJson(`${apiBase}/api/groups`).catch(() => null)]);
      const viewer = groups?.find(g => g.id === data.group_id)?.role === "viewer";
      const cats = data.categories || [];
      const picked = {};
      for (const cat of cats) {
        if (cat.user_votes?.length > 0) picked[cat.id] = { ranked: cat.user_votes.map(v => v.option_id) };
        else if (cat.user_vote) picked[cat.id] = { option_id: cat.user_vote.option_id, confidence: cat.user_vote.confidence || 1 };
      }
      picks.current = picked;
      setVotes(picked);
      setReadOnly(viewer);
      setIsAdmin(!!data.you_run);
      setWinners(savedAnswers(data));
      const more = askedToVote || cats.some(c => !picked[c.id] && !c.locked);
      setTab(data.status === "open" && !viewer && more ? "vote" : "results");
      setPoll(data);
      answers.current = answersIn(data);
    } catch (e) { setLoadError(e); }
  }

  // Answers that came in while you were looking: each is said once, wherever you are on the page.
  // One you set yourself you've seen.
  const answers = useRef(null), mine = useRef(new Set());
  const [justCalled, setJustCalled] = useState([]);
  function sayCalled(data) {
    const now = answersIn(data), before = answers.current;
    answers.current = now;
    const fresh = before ? data.categories.filter(c => now[c.id] && now[c.id] !== before[c.id]) : [];
    if (!fresh.length) return;
    setJustCalled(prev => [...prev, ...fresh.map(c => c.id)]);
    const news = fresh.filter(c => !mine.current.has(c.id));
    if (news.length > 2) popUp(data.status === "scored" ? "The results are in." : `${news.length} categories have been called.`);
    else news.forEach(c => popUp(`${c.title}: ${c.options.find(o => o.id === now[c.id])?.text}${c.your_kernels > 0 ? `. You had it, +${c.your_kernels} 🍿` : ""}`));
  }

  async function fetchPollQuiet() {
    // Refresh without resetting your ballot (live answers, the vote split, another organizer's answers).
    try {
      const data = await getJson(`${apiBase}/api/polls/${pollId}`, { cache: false });
      setPoll(data);
      sayCalled(data);
      setWinners(prev => {
        const next = savedAnswers(data);
        for (const [id, s] of Object.entries(winnerSaveStatus)) if (s === "saving" && prev[id]) next[id] = prev[id];
        return next;
      });
    } catch { /* what's on the page stays */ }
  }

  async function fetchLeaderboard() {
    // Organizers can preview an all-at-once poll's standings before they finalize.
    const preview = isAdmin && poll && poll.reveal !== "live" && poll.status !== "scored" ? "?preview=1" : "";
    setBoardError(null);
    try {
      setLeaderboard(await getJson(`${apiBase}/api/polls/${pollId}/leaderboard${preview}`, { cache: false }));
    } catch (e) { setBoardError(e); }
  }
  useEffect(() => { if (tab === "leaderboard") fetchLeaderboard(); }, [tab, isAdmin, poll?.status]);
  usePolling(fetchLeaderboard, 10000, tab === "leaderboard");

  // Picks save as you go, one save at a time per category: a change made while
  // one's on its way goes right after it, so what's kept is the last thing you
  // tapped. `wait`: the confidence slider, which moves a lot.
  const picks = useRef({});                            // your ballot right now
  const saves = useRef({});                            // { [categoryId]: { timer, busy, changed } }
  function change(catId, vote, wait = 0) {
    picks.current = { ...picks.current, [catId]: vote };
    setVotes(picks.current);
    const s = (saves.current[catId] ||= {});
    s.changed = true;
    clearTimeout(s.timer);
    if (wait) s.timer = setTimeout(() => save(catId), wait);
    else save(catId);
  }

  async function save(catId) {
    const s = saves.current[catId];
    clearTimeout(s.timer);
    if (s.busy || !s.changed) return;
    s.busy = true;
    setSaveStatus(prev => ({ ...prev, [catId]: "saving" }));
    let failed;
    do {
      s.changed = false;
      const v = picks.current[catId];
      const list = v.ranked ? v.ranked.map((option_id, i) => ({ category_id: catId, option_id, rank: i + 1 }))
        : [{ category_id: catId, option_id: v.option_id, confidence: v.confidence || 1 }];
      // Removing every ranked pick clears the category.
      failed = await send(`${apiBase}/api/polls/${pollId}/vote`, "POST", { votes: list, clear: list.length ? [] : [catId] }, { keepalive: true })
        .then(() => null, e => e);
    } while (s.changed);
    s.busy = false;
    setSaveStatus(prev => ({ ...prev, [catId]: failed ? "error" : "saved" }));
    // The deadline passed, or your Locks ran out in another window, while you were picking.
    if (["closed", "locks"].includes(failed?.data?.code)) setVoteError(failed.data.error);
    else if (!failed) setVoteError("");
    // Your pick unlocks this category's vote split; a "no" means something changed (closed, answered).
    if (!failed || (failed.status >= 400 && failed.status < 500)) fetchPollQuiet();
  }

  // Leaving with the slider's last move still waiting: save it now.
  const leaving = useRef(null);
  leaving.current = () => Object.keys(saves.current).forEach(id => save(Number(id)));
  useEffect(() => {
    const go = () => leaving.current();
    window.addEventListener("pagehide", go);
    return () => { window.removeEventListener("pagehide", go); go(); };
  }, []);

  const pick = (catId, optionId) => change(catId, { option_id: optionId, confidence: picks.current[catId]?.confidence || 1 });
  function rank(catId, optId) {
    const ranked = picks.current[catId]?.ranked || [];
    if (ranked.includes(optId)) change(catId, { ranked: ranked.filter(id => id !== optId) });
    else if (ranked.length < 3) change(catId, { ranked: [...ranked, optId] });
  }
  const setConfidence = (catId, val) =>
    change(catId, { ...picks.current[catId], confidence: Math.max(1, Math.min(10, parseInt(val) || 1)) }, poll.scoring_mode === "tiers" ? 0 : 400);
  const retry = catId => change(catId, picks.current[catId]);

  async function saveWinnerForCategory(catId, optionId) {
    setWinnerSaveStatus(prev => ({ ...prev, [catId]: "saving" }));
    try {
      mine.current.add(catId);
      await send(`${apiBase}/api/polls/${pollId}/categories/${catId}/winner`, "PUT", { option_id: optionId || null });
      setWinnerSaveStatus(prev => ({ ...prev, [catId]: "saved" }));
      fetchPollQuiet();   // a live poll shows it (and locks it) right away
    } catch {
      setWinnerSaveStatus(prev => ({ ...prev, [catId]: "error" }));
    }
  }

  async function manage(fn) {
    setManageError("");
    try { await fn(); await fetchPollQuiet(); } catch (e) { setManageError(e.data?.error || "That didn't work. Try again."); }
  }

  async function handleFinalize() {
    const answered = Object.keys(winners).length;
    const missing = (poll.categories || []).length - answered;
    const note = missing > 0 ? ` ${missing} ${missing === 1 ? "category has" : "categories have"} no answer and won't count.` : "";
    if (!(await askFirst("Finalize the results?", { yes: "Finalize", detail: `Kernels go to members' totals and everyone who voted gets their result in the bell.${note}` }))) return;
    setScoring(true);
    await manage(async () => { await send(`${apiBase}/api/polls/${pollId}/score`, "POST", {}); setTab("results"); changed("kernels"); });
    setScoring(false);
  }

  const handleEditAnswers = async () => {
    if (!(await askFirst("Edit the answers?", { yes: "Edit answers", detail: "Results are hidden again and the kernels come off members' totals until you finalize again." }))) return;
    manage(() => send(`${apiBase}/api/polls/${pollId}`, "PUT", { status: "closed" }).then(d => { changed("kernels"); return d; }));
  };
  const handleReopenVoting = async () => {
    if (!(await askFirst("Reopen voting?", { yes: "Reopen", detail: "Members can change their picks." }))) return;
    manage(() => send(`${apiBase}/api/polls/${pollId}`, "PUT", { status: "open" }));
  };
  const handleClosePoll = () => manage(() => send(`${apiBase}/api/polls/${pollId}`, "PUT", { status: "closed" }));

  const [layout, setLayout] = useState(() => {
    try { const v = localStorage.getItem(LAYOUT_KEY); if (v === "one" || v === "all") return v; } catch { /* private mode */ }
    return window.innerWidth < 768 ? "one" : "all";
  });
  const [current, setCurrent] = useState(0);
  const chooseLayout = v => { if (!v) return; setLayout(v); try { localStorage.setItem(LAYOUT_KEY, v); } catch { /* private mode */ } };

  const shut = [401, 403, 404].includes(loadError?.status);
  if (!poll && shut) return <WayIn kind="poll" apiBase={apiBase} id={pollId} onIn={fetchPoll} />;
  if (!poll) {
    return (
      <div className="page polls">
        <PageHeader title="Poll" back={{ to: "/play/polls", label: "Play" }} />
        {!loadError ? <Loading context="games" /> : <LoadError what="this poll" onRetry={fetchPoll} />}
      </div>
    );
  }

  const cats = poll.categories || [];
  const mode = poll.scoring_mode;
  const rules = rulesOf(poll);
  const live = poll.reveal === "live" && mode !== "none";
  const locksLeft = mode === "tiers" && rules.locks != null
    ? Math.max(0, rules.locks - cats.filter(c => votes[c.id]?.option_id && votes[c.id].confidence === LOCK).length) : null;
  const isPicked = c => (mode === "ranked" ? votes[c.id]?.ranked?.length > 0 : !!votes[c.id]?.option_id);
  const isDone = c => isPicked(c) || c.locked;          // nothing left to do there
  const totalCategories = cats.length;
  const votedCategories = cats.filter(isPicked).length;
  const doneCategories = cats.filter(isDone).length;
  const idx = Math.min(current, Math.max(0, cats.length - 1));
  const nextOpen = () => {
    const after = cats.findIndex((c, i) => i > idx && !isDone(c));
    const any = after === -1 ? cats.findIndex(c => !isDone(c)) : after;
    setCurrent(any === -1 ? Math.min(idx + 1, cats.length - 1) : any);
  };
  const choicesFor = cat => (
    <Choices cat={cat} mode={mode} rules={rules} locksLeft={locksLeft} vote={votes[cat.id]} status={saveStatus[cat.id]}
             onPick={pick} onRank={rank} onConfidence={setConfidence} onRetry={retry} />
  );
  const tabs = [
    ...(canVote ? [{ status: "vote", label: `Vote ${votedCategories}/${totalCategories}` }] : []),
    { status: "results", label: "Results" },
    ...(mode !== "none" ? [{ status: "leaderboard", label: "Leaderboard" }] : []),
  ];
  const score = poll.your_score;
  const answered = Object.keys(winners).length;
  const previewing = isAdmin && !live && poll.status !== "scored";

  return (
    <div className="page polls">
      <PageHeader title={poll.title} back={poll.lobby ? { to: "/play/friends", label: "With friends" } : poll.member === false ? { to: "/play/friends", label: "Play" } : { to: "/play/polls", label: "Play" }}
                  meta={[{ label: STATUS[poll.status] || poll.status, gold: poll.status === "open" },
                         { label: TYPE_LABELS[poll.poll_type] || "Poll" }, { label: scoringLabel(poll) },
                         ...(mode !== "none" ? [{ label: `Answers: ${REVEAL_LABELS[live ? "live" : "final"].toLowerCase()}` }] : []),
                         { label: `${totalCategories} ${totalCategories === 1 ? "category" : "categories"}` }]} />
      {poll.description && <p className="pv-desc">{poll.description}</p>}
      {mode !== "none" && <p className="pv-rules-line">{rulesText(mode, rules)}</p>}
      {poll.status === "open" && poll.closes_at && (
        <p className="pv-closes">Voting closes {dayDateAt(poll.closes_at)} ({untilText(poll.closes_at)})</p>
      )}
      {poll.status === "open" && <SendLink it={poll} kind="poll" title={poll.title} />}
      {readOnly && poll.status === "open" && <p className="ui-hint">You're read-only in this club: you can follow the poll and its results, but not vote.</p>}

      {isAdmin && (
        <section className="pv-manage" aria-label="Manage this poll">
          <div className="pv-manage-row">
            <span className="pv-label">Manage</span>
            {poll.status === "open" && <button className="btn btn-sm" onClick={handleClosePoll}>Close voting</button>}
            {poll.status === "closed" && <button className="btn btn-sm" onClick={handleReopenVoting}>Reopen voting</button>}
            {poll.status === "scored" && <button className="btn btn-sm" onClick={handleEditAnswers}>Edit answers</button>}
            {poll.status !== "scored" && mode !== "none" && (
              <button className="btn btn-sm btn-primary" onClick={handleFinalize} disabled={scoring || answered === 0}
                      title={answered === 0 ? "Set the answers on the Results tab first" : undefined}>
                {scoring ? "Finalizing…" : "Finalize results"}
              </button>
            )}
            <Link className="btn btn-sm btn-ghost" to={`/polls/${poll.id}/edit`}>Edit poll</Link>
          </div>
          {poll.status !== "scored" && mode !== "none" && (
            <p className="ui-hint">
              {live ? `Set each answer on the Results tab as it's announced (${answered} of ${totalCategories} so far). It shows right away, and that category stops taking votes. Finalize at the end to add everyone's kernels.`
                    : `Set each answer on the Results tab (${answered} of ${totalCategories} so far). Everyone sees them when you finalize.`}
            </p>
          )}
          <ActionError>{manageError}</ActionError>
          {poll.discord && <PollDiscord poll={poll} apiBase={apiBase} onChange={fetchPollQuiet} />}
          {poll.guests?.length > 0 && <Guests guests={poll.guests} onOut={g => manage(() => send(`${apiBase}/api/polls/${pollId}/guests/${g.id}`, "DELETE"))} />}
        </section>
      )}

      <ActionError>{voteError}</ActionError>
      <div className="pv-tabs">
        <Segmented label="View" options={tabs} value={tab} onChange={v => v && setTab(v)} />
        {tab === "vote" && <Segmented label="Ballot layout" options={LAYOUTS} value={layout} onChange={chooseLayout} />}
      </div>

      {tab === "vote" && canVote && (
        <div className="pv-ballot">
          <div className="pv-progress big" aria-label={`${votedCategories} of ${totalCategories} picked`}>
            <span className="pv-progress-bar"><span style={{ width: `${totalCategories ? (doneCategories / totalCategories) * 100 : 0}%` }} /></span>
            <span className="pv-progress-text">
              {doneCategories === totalCategories ? "All picked. Change anything until voting closes." : `${votedCategories} of ${totalCategories} picked, saved as you go.`}
              {live && poll.decided > 0 ? ` ${poll.decided} answered so far.` : ""}
              {locksLeft !== null ? ` ${locksLeft} of ${rules.locks} Locks left.` : ""}
            </span>
          </div>

          {layout === "one" ? (
            <>
              <div className="pv-jump" role="tablist" aria-label="Categories">
                {cats.map((c, i) => (
                  <button key={c.id} type="button" role="tab" aria-selected={i === idx} title={c.title}
                          className={`pv-jump-dot${i === idx ? " current" : ""}${isDone(c) ? " done" : ""}`} onClick={() => setCurrent(i)}>
                    {c.locked ? <Icon name="lock" size={14} label={`${i + 1}, answered`} /> : i + 1}
                  </button>
                ))}
              </div>
              {cats[idx] && (
                <article className="pv-cat one">
                  <h2 className="pv-cat-title"><span>{idx + 1} / {cats.length}</span>{cats[idx].title}</h2>
                  {choicesFor(cats[idx])}
                  <div className="pv-step">
                    <button className="btn" disabled={idx === 0} onClick={() => setCurrent(idx - 1)}>‹ Back</button>
                    <button className="btn btn-primary" disabled={cats.every(isDone) && idx === cats.length - 1} onClick={nextOpen}>
                      {cats.every(isDone) ? "Next ›" : "Next unpicked ›"}
                    </button>
                  </div>
                </article>
              )}
            </>
          ) : (
            cats.map((c, i) => (
              <article key={c.id} className={`pv-cat${isDone(c) ? " done" : ""}`}>
                <h2 className="pv-cat-title"><span>{i + 1}</span>{c.title}</h2>
                {choicesFor(c)}
              </article>
            ))
          )}
        </div>
      )}

      {tab === "results" && (
        <div className="pv-results">
          {score && (
            <div className="pv-score" role="group" aria-label="Your score">
              <strong><RollUp>{signed(score.kernels)}</RollUp> 🍿</strong>
              <Facts label="How you did" items={[
                { label: "Right", value: `${score.correct} of ${score.total}` },
                { label: "Place", value: `${ORDINAL(score.place)} of ${score.of}`, tone: score.place === 1 ? "gold" : undefined },
                poll.status !== "scored" && { label: "Answered so far", value: `${poll.decided} of ${totalCategories}` },
              ]} />
              <ShareResult send={poll.send} />
            </div>
          )}
          {mode !== "none" && poll.status !== "scored" && !isAdmin && (
            <p className="ui-hint">{live ? "Answers show here as they're set." : "Answers show here when the results are finalized."}</p>
          )}
          {cats.map((cat, i) => {
            const splitHidden = !cat.vote_distribution;
            const dist = cat.vote_distribution || {};
            const totalVotes = Object.values(dist).reduce((a, b) => a + b, 0);
            const userVotes = cat.user_votes || [];
            const correctId = cat.correct_option_id;
            const isRanked = mode === "ranked";
            const pics = pictured(cat.options);
            const answer = cat.options.find(o => o.id === correctId);
            const called = mode === "tiers" && cat.user_vote ? `your ${TIERS[(cat.user_vote.confidence || 1) - 1]}` : "your pick";
            return (
              <article key={cat.id} className={`pv-cat${justCalled.includes(cat.id) ? " called" : ""}`}>
                <h2 className="pv-cat-title"><span>{i + 1}</span>{cat.title}{cat.locked && <span className="pv-cat-locked">answered</span>}</h2>
                {pics && answer && <AnswerWinner option={answer} fresh={justCalled.includes(cat.id)} />}
                {splitHidden && <p className="ui-hint">Pick yours to see how everyone voted.</p>}
                <div className="pv-bars">
                  {cat.options.map(opt => {
                    const count = dist[opt.id] || 0;
                    const pct = totalVotes > 0 ? Math.round((count / totalVotes) * 100) : 0;
                    const isWinner = correctId === opt.id;
                    const mine = isRanked ? userVotes.find(v => v.option_id === opt.id) : null;
                    const isMine = isRanked ? !!mine : cat.user_vote?.option_id === opt.id;
                    const earned = isMine && correctId && cat.your_kernels !== undefined && (isWinner || !isRanked) ? ` ${signed(cat.your_kernels)} 🍿` : "";
                    return (
                      <div key={opt.id} className={`pv-bar${isWinner ? " winner" : ""}${isMine ? " mine" : ""}${isMine && correctId ? (isWinner ? " right" : " wrong") : ""}`}>
                        <span className="pv-bar-fill" style={{ width: `${splitHidden ? 0 : pct}%` }} />
                        {pics && <AnswerPic option={opt} className="pv-bar-pic" />}
                        <span className="pv-bar-label">
                          {isWinner && <Icon name="tournament" size={16} label="The answer:" />} {opt.text}{opt.extra?.detail && <span className="pv-bar-line">{opt.extra.detail}</span>}
                          {isMine && <span className="pv-bar-you">{isRanked ? `your #${mine.rank}` : called}{correctId && <> <Icon name={isWinner ? "check" : "cross"} size={14} label={isWinner ? "right" : "wrong"} /></>}{earned}</span>}
                        </span>
                        {!splitHidden && <span className="pv-bar-count">{count} ({pct}%)</span>}
                      </div>
                    );
                  })}
                </div>
                {isAdmin && poll.status !== "scored" && mode !== "none" && (
                  <label className="pv-winner">
                    <span>Answer</span>
                    <Select size="sm" value={winners[cat.id] || ""}
                            options={[{ value: "", label: "Not yet" }, ...cat.options.map(opt => ({ value: opt.id, label: opt.extra?.detail ? `${opt.text} (${opt.extra.detail})` : opt.text }))]}
                            onChange={v => {
                              const val = v ? parseInt(v) : null;
                              setWinners(prev => { const next = { ...prev }; if (val) next[cat.id] = val; else delete next[cat.id]; return next; });
                              saveWinnerForCategory(cat.id, val);
                            }} />
                    <span className={`pv-saved ${winnerSaveStatus[cat.id] || ""}`}>
                      {winnerSaveStatus[cat.id] === "saving" ? "Saving…" : winnerSaveStatus[cat.id] === "saved" ? (live ? "Saved. Members see it now" : "Saved") : winnerSaveStatus[cat.id] === "error" ? "Couldn't save" : ""}
                    </span>
                  </label>
                )}
              </article>
            );
          })}
        </div>
      )}

      {tab === "leaderboard" && (
        <div className="pv-board">
          {!leaderboard && <CardState what="the standings" error={boardError} onRetry={fetchLeaderboard} />}
          {previewing && leaderboard?.length > 0 && (
            <p className="ui-hint">A preview from the answers you've set. Members see the standings when you finalize.</p>
          )}
          {leaderboard?.length === 0 && (
            <p className="pv-empty">
              {poll.status === "scored" ? "Nobody picked in the answered categories." : live ? "Standings appear as answers come in." : "Standings appear when the results are finalized."}
            </p>
          )}
          {leaderboard?.map((entry, i) => (
            <div key={entry.user.id} className={`pv-board-row${entry.user.id === user?.id ? " me" : ""}`}>
              <Place n={i + 1} className="pv-board-rank" />
              <Avatar user={entry.user} size={28} link />
              <PersonLink user={entry.user} className="pv-board-name" />
              <span className="pv-board-stats">{entry.correct} of {entry.total} right</span>
              <span className="pv-board-kernels">{signed(entry.kernels)} 🍿</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
