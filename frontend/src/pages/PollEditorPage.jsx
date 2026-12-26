import { useState, useEffect } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AI_WAIT, getJson, send, useJson } from "../api";
import ActionError from "../ui/ActionError";
import Icon from "../ui/Icon";
import PageHeader, { SectionTitle } from "../ui/PageHeader";
import { Segmented } from "../ui/TicketRow";
import { ShareWhen } from "../ui/DiscordShare";
import { useShell } from "../shell/AppShell";
import { TYPE_LABELS, REVEAL_LABELS, REVEAL_HINTS } from "../components/PollList";
import PollScoring from "../components/PollScoring";
import { CONFIDENCE, CONFIDENCE_HINTS, DEFAULT_RULES, rulesText, scoringLabel } from "../components/pollRules";
import { AnswerPic, AnswerStrip, answerImage } from "../ui/AnswerCard";
import SuggestInput from "../ui/SuggestInput";
import ToggleChip from "../ui/ToggleChip";
import "./Polls.css";
import { runsClub } from "../roles";
import { askFirst } from "../ui/ask";
import Loading from "../ui/Loading";

const TYPES = [{ status: "standard", label: "Opinion" }, { status: "prediction", label: "Prediction" }];
const MODES = {
  standard: [{ status: "none", label: "Plain vote" }, { status: "ranked", label: "Ranked top 3" }],
  prediction: [{ status: "single", label: "One pick" }, { status: "tiers", label: "Confidence" }, { status: "ranked", label: "Ranked top 3" }],
};
const LEVELS = Object.entries(CONFIDENCE).map(([status, label]) => ({ status, label: `${label}: ${CONFIDENCE_HINTS[status]}` }));
const REVEALS = [{ status: "final", label: REVEAL_LABELS.final }, { status: "live", label: REVEAL_LABELS.live }];
// A live poll in the club's Discord (app.LIVE_DISCORD): its own post keeps the standings, a reply per answer, or both.
const LIVE_DISCORD = [{ status: "post", label: "Update the poll's post" }, { status: "feed", label: "Post each answer" },
                      { status: "both", label: "Both" }];
const LIVE_DISCORD_HINTS = {
  post: "The poll's post keeps its standings up to date. Edits don't notify anyone.",
  feed: "Each answer goes up as a new reply under the poll: the winner, who got it and who missed. Standings only when the lead changes, and at the end.",
  both: "The poll's post keeps its standings, and each answer also goes up as a new reply under it.",
};
const DEADLINES = [{ status: "manual", label: "When I close it" }, { status: "at", label: "At a set time" }];
// What a draft is based on: the club's local showings, or films in general.
const SCOPES = [{ status: "playing", label: "Local showings" }, { status: "all", label: "All films" }];
const SCOPE_KEY = "cinemaclub_draft_scope";
const EXAMPLES = ["Spookiest Halloween movies playing this month", "Best films of 1999", "Best repertory screening this fall"];
const MAX_CATEGORIES = 40, MAX_OPTIONS = 15;           // poll_ai's, the most a draft has
const blankCategory = () => ({ title: "", options: [{ text: "" }, { text: "" }] });
// A long poll opens with its categories folded to a line each: read down them, open one to change it.
const FOLD_PAST = 3;
const fold = categories => categories.map(c => ({ ...c, folded: categories.length > FOLD_PAST }));
const BLANK = { title: "", description: "", poll_type: "standard", scoring_mode: "none", reveal: "final", closes: "", rules: {},
                live_discord: "both", categories: [blankCategory()] };

// <input type="datetime-local"> value an hour or so from now (the default deadline).
function soon() {
  const d = new Date(Date.now() + 2 * 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
}

// New poll (R6a): describe it and the AI drafts it, or build it by hand —
// either way you edit everything before it's created. ?draft=<id> opens a
// draft made in Discord (/play, New poll). /polls/<id>/edit is the same form for
// a poll that exists: fix names, add or remove categories and nominees,
// change the deadline — and, until someone votes, how it's scored.
// ?with=friends (and for anybody with no club): a poll outside any club (pages/FriendsPlay.jsx), which anyone may make, by hand.
export default function PollEditorPage({ apiBase, activeGroupId: clubId }) {
  const navigate = useNavigate();
  const { pollId } = useParams();
  const editing = !!pollId;
  const [params] = useSearchParams();
  const shell = useShell();
  const forFriends = !editing && (params.get("with") === "friends" || !clubId);
  const { data: theirs } = useJson(forFriends ? `${apiBase}/api/friends` : null);
  const mine = theirs?.lobbies.find(l => l.mine);
  const [ask, setAsk] = useState("");
  const [scope, setScopeState] = useState(() => { try { return localStorage.getItem(SCOPE_KEY) === "all" ? "all" : "playing"; } catch { return "playing"; } });
  const setScope = v => { if (!v) return; setScopeState(v); try { localStorage.setItem(SCOPE_KEY, v); } catch { /* private mode */ } };
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState("");
  const [form, setForm] = useState(BLANK);
  const [poll, setPoll] = useState(null);              // editing: the poll as it is
  const friends = forFriends || !!poll?.lobby;
  const activeGroupId = poll?.group_id || (forFriends ? mine?.id : clubId);
  const canRun = friends || !!poll?.you_run || runsClub(shell?.role);
  const [draftId, setDraftId] = useState(null);
  const [notes, setNotes] = useState("");
  const [announce, setAnnounce] = useState(() => ({ when: shell?.user?.share_prefs?.poll === "never" ? "none" : "now" }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  // Only members in the club's Discord server (with Discord linked) can announce there.
  const canAnnounce = !editing && !friends && !!(shell?.group?.discord && shell?.user?.discord_clubs?.includes(shell.group.id));
  const scoringSet = editing && poll?.has_votes;      // members have picked: how it's scored stays
  const showDeadline = !editing || poll?.status === "open";

  function applyDraft(d) {
    setForm(f => ({ ...f, title: d.title, description: d.description || "", poll_type: d.poll_type, scoring_mode: d.scoring_mode,
                    rules: { ...DEFAULT_RULES[d.scoring_mode], ...d.rules },
                    ...(d.reveal ? { reveal: d.reveal } : {}), ...(d.closes_at ? { closes: d.closes_at } : {}),
                    ...(d.live_discord ? { live_discord: d.live_discord } : {}),
                    categories: fold(d.categories.map(c => ({ title: c.title, options: c.options.map(o => ({ text: o.text, extra: o.extra })) }))) }));
    setDraftId(d.id);
    setNotes(d.notes || "");
  }

  // A draft from Discord's "Open in editor".
  useEffect(() => {
    const id = params.get("draft");
    if (!id || editing) return;
    getJson(`${apiBase}/api/poll-drafts/${id}`)
      .then(d => { applyDraft(d); setAsk(d.prompt || ""); if (d.scope) setScopeState(d.scope); })
      .catch(() => setDraftError("That draft couldn't be opened (it may belong to another club)."));
  }, [apiBase, params, editing]);

  // Editing: the poll as it stands.
  useEffect(() => {
    if (!editing) return;
    getJson(`${apiBase}/api/polls/${pollId}`, { cache: false }).then(p => {
      setPoll(p);
      setForm({ title: p.title, description: p.description || "", poll_type: p.poll_type, scoring_mode: p.scoring_mode,
                rules: { ...DEFAULT_RULES[p.scoring_mode], ...p.rules }, reveal: p.reveal || "final", closes: p.status === "open" ? (p.closes_at_local || "") : "",
                live_discord: p.live_discord || "both",
                categories: fold(p.categories.map(c => ({ id: c.id, title: c.title, picked: c.vote_count > 0,
                                                          options: c.options.map(o => ({ id: o.id, text: o.text, extra: o.extra })) }))) });
    }).catch(() => setError("That poll couldn't be opened."));
  }, [apiBase, pollId, editing]);

  // This season's awards ballots: each is just a ready-written ask for the same draft.
  const { data: readyMade, reload: reloadReady } = useJson(!editing && !friends && canRun && activeGroupId ? `${apiBase}/api/groups/${activeGroupId}/polls/ready-made` : null);
  const [withTv, setWithTv] = useState(false);

  async function draft(prompt) {
    if (prompt.trim().length < 3) return;
    setDrafting(true);
    setDraftError("");
    setNotes("");
    try {
      applyDraft(await send(`${apiBase}/api/groups/${activeGroupId}/polls/draft`, "POST", { prompt, scope }, AI_WAIT));
    } catch (e) {
      setDraftError(e.data?.error || "Couldn't draft that right now. You can still build the poll by hand below.");
    } finally { setDrafting(false); reloadReady(); }
  }
  function draftReady(b) {
    const prompt = `${b.prompt}${b.tv && withTv ? " with TV" : ""}`;
    setAsk(prompt);
    draft(prompt);
  }

  // Films and people for an answer being typed.
  const suggest = (q, signal) => getJson(`${apiBase}/api/groups/${activeGroupId}/polls/suggest?${new URLSearchParams({ q })}`,
                                         { signal, retries: 0, cache: false }).then(d => d?.results || []);

  const set = changes => setForm(f => ({ ...f, ...changes }));
  const setCat = (i, changes) => set({ categories: form.categories.map((c, j) => (j === i ? { ...c, ...changes } : c)) });
  const setOpt = (i, k, changes) => setCat(i, { options: form.categories[i].options.map((o, j) => (j === k ? { ...o, ...changes } : o)) });
  // Renaming keeps the nominee (its picks and its picture); clearing the name takes the picture too.
  const rename = (i, k, text) => setOpt(i, k, text.trim() ? { text } : { text, extra: undefined });
  const noPicture = ({ photo_url, poster_url, ...rest } = {}) => rest;       // eslint-disable-line no-unused-vars
  const move = (list, from, to) => { const next = [...list]; const [x] = next.splice(from, 1); next.splice(to, 0, x); return next; };

  function setType(t) {
    if (!t) return;
    set({ poll_type: t });
    if (t === "standard" ? !MODES[t].some(m => m.status === form.scoring_mode) : form.scoring_mode === "none") setMode(MODES[t][0].status);
  }
  const setMode = m => m && set({ scoring_mode: m, rules: DEFAULT_RULES[m] });

  const scored = form.scoring_mode !== "none";
  const deadline = form.closes ? "at" : "manual";
  // One question doesn't need a name of its own: it's the poll's.
  const titleOf = c => c.title.trim() || (form.categories.length === 1 ? form.title.trim() : "");
  const ready = form.title.trim() && form.categories.some(c => titleOf(c) && c.options.filter(o => o.text.trim()).length >= 2);

  async function save() {
    setSaving(true);
    setError("");
    const categories = form.categories
      .map(c => ({ ...(c.id ? { id: c.id } : {}), title: titleOf(c),
                   options: c.options.filter(o => o.text.trim()).map(o => ({ ...(o.id ? { id: o.id } : {}), text: o.text.trim(), extra: o.extra })) }))
      .filter(c => c.title && c.options.length >= 2);
    const body = {
      title: form.title, description: form.description, categories, live_discord: form.live_discord,
      ...(showDeadline ? { closes_at: form.closes || null } : {}),
      ...(scoringSet ? {} : { poll_type: form.poll_type, scoring_mode: form.scoring_mode, rules: form.rules, reveal: scored ? form.reveal : "final" }),
    };
    try {
      if (editing) {
        await send(`${apiBase}/api/polls/${pollId}`, "PUT", body);
        navigate(`/polls/${pollId}`);
      } else {
        const made = await send(`${apiBase}/api/groups/${activeGroupId}/polls`, "POST", {
          ...body, draft_id: draftId,
          ...(canAnnounce ? { announce: announce.when, announce_at: announce.when === "later" ? announce.at : undefined } : {}),
        });
        navigate(`/polls/${made.id}`);
      }
    } catch (e) {
      setError(e.data?.error || (editing ? "Couldn't save the changes. Try again." : "Couldn't create the poll. Try again."));
    } finally { setSaving(false); }
  }

  async function remove() {
    const warn = poll?.status === "scored" ? " Members lose the kernels it gave them." : "";
    if (!(await askFirst("Delete this poll?", { yes: "Delete poll", danger: true, detail: `Its votes go too, and this can't be undone.${warn}` }))) return;
    try {
      await send(`${apiBase}/api/polls/${pollId}`, "DELETE");
      navigate(friends ? "/play/friends" : "/play/polls");
    } catch (e) { setError(e.data?.error || "Couldn't delete it. Try again."); }
  }

  const back = editing ? { to: `/polls/${pollId}`, label: "The poll" } : friends ? { to: "/play/friends", label: "With friends" } : { to: "/play/polls", label: "Play" };
  if (forFriends && theirs && !mine) return <Navigate to="/play/friends" replace />;        // a name, first
  if (!canRun && !(editing && !poll && !error)) {
    return (
      <div className="page">
        <PageHeader title={editing ? "Edit poll" : "New poll"} back={back} />
        <p className="pv-empty">Organizers and admins make polls. Ask a club admin for the Organizer role.</p>
      </div>
    );
  }
  if (editing ? !poll : friends && !mine) {
    return (
      <div className="page">
        <PageHeader title={editing ? "Edit poll" : "New poll"} back={back} />
        {error ? <ActionError>{error}</ActionError> : <Loading label="Loading the poll" />}
      </div>
    );
  }

  return (
    <div className="page polls">
      <PageHeader title={editing ? "Edit poll" : "New poll"} back={back} />

      {!editing && !friends && (
        <form className="pv-ask" onSubmit={e => { e.preventDefault(); draft(ask); }}>
          <label className="pv-label" htmlFor="pv-ask">Describe the poll you want</label>
          <div className="pv-ask-row">
            <input id="pv-ask" className="share-input" value={ask} maxLength={300} onChange={e => setAsk(e.target.value)}
                   placeholder="e.g. spookiest Halloween movies playing this month" />
            <button className="btn btn-primary" disabled={drafting || ask.trim().length < 3}>{drafting ? "Drafting…" : "Draft it"}</button>
          </div>
          <div className="pv-scope">
            <span className="pv-label">Based on</span>
            <Segmented label="Based on" options={SCOPES} value={scope} onChange={setScope} />
            <span className="ui-hint">{scope === "playing" ? "Options come from films playing at the club's theatres." : "Any films, not tied to what's playing."}</span>
          </div>
          <div className="pv-examples">
            {EXAMPLES.map(x => <button key={x} type="button" className="chip" onClick={() => setAsk(x)}>{x}</button>)}
          </div>
          {readyMade?.length > 0 && (
            <div className="pv-ready" role="group" aria-label="Ready-made awards ballots">
              <span className="pv-label">Ready-made ballots</span>
              {readyMade.map(b => (
                <div key={b.key} className="pv-ready-row">
                  <button type="button" className="btn btn-sm" disabled={drafting || b.state === "waiting"} onClick={() => draftReady(b)}>{b.label}</button>
                  <span className="ui-hint">{b.note}</span>
                  {b.tv && b.state !== "waiting" && <ToggleChip on={withTv} onClick={() => setWithTv(v => !v)}>TV categories too</ToggleChip>}
                </div>
              ))}
            </div>
          )}
          {drafting && <p className="ui-hint">Drafting it{scope === "playing" ? " from what's playing" : ""}. A few seconds, or up to a minute when it has to look up nominees.</p>}
          <ActionError>{draftError}</ActionError>
          {draftId && !drafting && <p className="ui-hint">Drafted. Edit anything below, then create it.</p>}
          {notes && <p className="pv-note"><Icon name="warning" size={16} /> {notes}</p>}
        </form>
      )}

      <SectionTitle>The poll</SectionTitle>
      <div className="pv-form">
        <label className="pv-label" htmlFor="pv-title">Title</label>
        <input id="pv-title" className="share-input" value={form.title} maxLength={120} onChange={e => set({ title: e.target.value })} />
        <label className="pv-label" htmlFor="pv-desc">Description (optional)</label>
        <textarea id="pv-desc" className="share-input" rows={2} value={form.description} maxLength={400} onChange={e => set({ description: e.target.value })} />
        {scoringSet ? (
          <div className="pv-set">
            <span className="pv-label">How it's scored</span>
            <p>{TYPE_LABELS[form.poll_type]} · {scoringLabel(form)}{scored ? ` · Answers: ${REVEAL_LABELS[form.reveal].toLowerCase()}` : ""}</p>
            <p className="ui-hint">{friends ? "People" : "Members"} have voted, so this stays as it is: their picks were made for it.</p>
          </div>
        ) : (
          <>
            <div className="pv-row">
              <div>
                <span className="pv-label">Type</span>
                <Segmented label="Type" options={TYPES} value={form.poll_type} onChange={setType} />
              </div>
              <div>
                <span className="pv-label">Scoring</span>
                <Segmented label="Scoring" options={MODES[form.poll_type]} value={form.scoring_mode === "confidence" ? "tiers" : form.scoring_mode}
                           onChange={setMode} />
              </div>
              {CONFIDENCE[form.scoring_mode] && (
                <div>
                  <span className="pv-label">How sure</span>
                  <Segmented label="How sure" options={LEVELS} value={form.scoring_mode} onChange={setMode} />
                </div>
              )}
              {scored && (
                <div>
                  <span className="pv-label">Show answers</span>
                  <Segmented label="Show answers" options={REVEALS} value={form.reveal} onChange={v => v && set({ reveal: v })} />
                </div>
              )}
            </div>
            <p className="ui-hint">
              {form.poll_type === "prediction" ? "Has right answers you'll mark later; correct picks earn kernels." : "Opinions: no right answers."}
              {" "}{rulesText(form.scoring_mode, form.rules)}{scored ? ` ${REVEAL_HINTS[form.reveal]}` : ""}
            </p>
            {scored && <PollScoring mode={form.scoring_mode} rules={form.rules} onChange={rules => set({ rules })} />}
          </>
        )}

        {scored && form.reveal === "live" && !friends && (
          <div className="pv-live-discord">
            <span className="pv-label">In Discord, as answers come in</span>
            <Segmented label="In Discord, as answers come in" options={LIVE_DISCORD} value={form.live_discord}
                       onChange={v => v && set({ live_discord: v })} />
            <p className="ui-hint">{LIVE_DISCORD_HINTS[form.live_discord]} Only if the poll is posted in the club's channel.</p>
          </div>
        )}

        {showDeadline && <div className="pv-deadline">
          <span className="pv-label">Voting closes</span>
          <div className="pv-deadline-row">
            <Segmented label="Voting closes" options={DEADLINES} value={deadline}
                       onChange={v => v && set({ closes: v === "at" ? (form.closes || soon()) : "" })} />
            {deadline === "at" && (
              <input type="datetime-local" className="share-input pv-deadline-at" value={form.closes} aria-label="Voting closes at"
                     onChange={e => set({ closes: e.target.value })} />
            )}
          </div>
          <p className="ui-hint">
            {deadline === "at" ? "It closes by itself then, on the club's clock. Set it to when the ceremony or the weekend starts."
                               : "Open until you tap Close voting."}
          </p>
        </div>}

        {form.categories.map((c, i) => c.folded ? (
          <button key={c.id || `new-${i}`} type="button" className="pv-edit-fold" aria-expanded="false" onClick={() => setCat(i, { folded: false })}>
            <span className="pv-edit-fold-name"><strong>{c.title}</strong><span>{c.options.length} answers</span></span>
            <AnswerStrip options={c.options} />
            <span className="pv-edit-fold-go">Edit</span>
          </button>
        ) : (
          <fieldset key={c.id || `new-${i}`} className="pv-edit-cat">
            <div className="pv-edit-cat-head">
              <input className="share-input" placeholder={form.categories.length === 1 ? "The question, if it isn't the title" : `Category ${i + 1} (e.g. Best Picture)`} value={c.title} maxLength={200}
                     onChange={e => setCat(i, { title: e.target.value })} aria-label={`Category ${i + 1} title`} />
              <button type="button" className="share-link" disabled={i === 0} onClick={() => set({ categories: move(form.categories, i, i - 1) })} aria-label="Move up">↑</button>
              <button type="button" className="share-link" disabled={i === form.categories.length - 1} onClick={() => set({ categories: move(form.categories, i, i + 1) })} aria-label="Move down">↓</button>
              {form.categories.length > 1 && !c.picked && (
                <button type="button" className="share-link" onClick={() => set({ categories: form.categories.filter((_, j) => j !== i) })}>Remove</button>
              )}
            </div>
            {c.options.map((o, k) => (
              <div key={o.id || `new-${k}`} className="pv-edit-opt">
                {answerImage(o.extra) ? (
                  <button type="button" className="pv-edit-pic" title="Take the picture off" aria-label={`Take ${o.text}'s picture off`}
                          onClick={() => setOpt(i, k, { extra: noPicture(o.extra) })}>
                    <AnswerPic option={o} /><span aria-hidden="true">×</span>
                  </button>
                ) : <span className="pv-edit-opt-dot" />}
                <div className="pv-edit-opt-fields">
                  <SuggestInput value={o.text} maxLength={200} placeholder={`Option ${k + 1}: a film, a person or anything`} label={`Category ${i + 1} option ${k + 1}`}
                                search={suggest} onChange={text => rename(i, k, text)} onPick={r => setOpt(i, k, { text: r.text, extra: r.extra })} />
                  {o.extra?.kind && (o.extra.detail == null && o.extra.kind !== "person" ? (
                    <button type="button" className="share-link pv-edit-more" onClick={() => setOpt(i, k, { extra: { ...o.extra, detail: "" } })}
                            aria-label={`Category ${i + 1} option ${k + 1}: add a second line`}>＋ Line under it</button>
                  ) : (
                    <input className="share-input pv-edit-detail" value={o.extra.detail || ""} maxLength={120}
                           placeholder={o.extra.kind === "person" ? "For which film? (optional)" : "A line under it (optional)"}
                           aria-label={`Category ${i + 1} option ${k + 1}, second line`}
                           onChange={e => setOpt(i, k, { extra: { ...o.extra, detail: e.target.value } })} />
                  ))}
                </div>
                {c.options.length > 2 && (
                  <button type="button" className="share-link" aria-label="Remove option"
                          onClick={() => setCat(i, { options: c.options.filter((_, j) => j !== k) })}>×</button>
                )}
              </div>
            ))}
            <div className="pv-edit-cat-foot">
              {c.options.length < MAX_OPTIONS && (
                <button type="button" className="share-link" onClick={() => setCat(i, { options: [...c.options, { text: "" }] })}>＋ Option</button>
              )}
              {form.categories.length > FOLD_PAST && c.title.trim() && (
                <button type="button" className="share-link" onClick={() => setCat(i, { folded: true })}>Done</button>
              )}
            </div>
          </fieldset>
        ))}
        {form.categories.length < MAX_CATEGORIES && (
          <button type="button" className="btn btn-sm" onClick={() => set({ categories: [...form.categories, blankCategory()] })}>＋ Category</button>
        )}
        {editing && <p className="ui-hint">Rename anything any time. A category or nominee someone has picked can't be removed.</p>}

        {canAnnounce && (
          <div className="pv-announce">
            <span className="pv-label">Announce in Discord</span>
            <ShareWhen value={announce} onChange={setAnnounce} allowNone />
          </div>
        )}
        <ActionError>{error}</ActionError>
        <div className="pv-form-foot">
          {editing && <button type="button" className="btn btn-ghost pv-danger" onClick={remove}>Delete poll</button>}
          <Link className="btn btn-ghost" to={back.to}>Cancel</Link>
          <button className="btn btn-primary" onClick={save} disabled={!ready || saving || (announce.when === "later" && !announce.at && canAnnounce)}>
            {saving ? "Saving…" : editing ? "Save changes" : "Create poll"}
          </button>
        </div>
      </div>
    </div>
  );
}
