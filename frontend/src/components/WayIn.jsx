import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { clearCache, getJson, send, useJson } from "../api";
import { useShell } from "../shell/AppShell";
import ActionError, { useAction } from "../ui/ActionError";
import Icon from "../ui/Icon";
import Loading, { LoadError } from "../ui/Loading";
import PageHeader from "../ui/PageHeader";
import Panel from "../ui/Panel";

// Instead of a poll, a challenge or a tournament you can't open: how to get to it (routes/links.py). With the link it was sent
// by (`?k=`), a name is enough. In the club's Discord server is in the club: one press. Without either, what there is: Discord,
// signing in, the button under the post, and the games anybody can play.
const WHAT = { poll: "poll", challenge: "challenge", tournament: "tournament" };
const GO = { poll: "Vote", challenge: "Join in", tournament: "Join in" };

// In a club's Discord server, and not in the club yet: one press (joining.come_in). `servers`: way-in's. Also on the Clubs page.
export function ComeIn({ servers, apiBase, onIn }) {
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  async function go() {
    setBusy(true);
    const got = await run(() => send(`${apiBase}/api/me/come-in`, "POST", {}), "Couldn't let you in. Try again.");
    setBusy(false);
    if (got) { clearCache(); onIn(got.clubs); }
  }
  return servers.length > 0 && (
    <Panel tone="gold" className="come-in" title={`You're in ${servers.map(s => s.name).join(" and ")}`}
           actions={<button type="button" className="btn btn-primary" disabled={busy} onClick={go}>{busy ? "One second…" : "Come in"}</button>}>
      <p>Being in the club's Discord server means you're in the club here too.</p>
      <ActionError>{error}</ActionError>
    </Panel>
  );
}

export default function WayIn({ kind, id, apiBase, onIn }) {
  const shell = useShell() || {};
  const { user, setUser, refreshGroups, groupId } = shell;
  const { pathname, search } = useLocation();
  const [params] = useSearchParams();
  const k = params.get("k") || "";
  const [d, setD] = useState(null);
  const [lost, setLost] = useState(null);
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, run] = useAction();
  const { data: providers } = useJson(`${apiBase}/api/auth/providers`);
  const load = () => {
    setLost(null);
    getJson(`${apiBase}/api/way-in?${new URLSearchParams({ kind, id, k })}`, { cache: false }).then(setD).catch(setLost);
  };
  useEffect(load, [kind, id, k, user?.id]);        // eslint-disable-line react-hooks/exhaustive-deps

  const what = WHAT[kind], Title = what[0].toUpperCase() + what.slice(1);
  if (!d) {
    return (
      <div className="page">
        <PageHeader title={Title} back={{ to: "/play", label: "Play" }} />
        {lost ? <LoadError what={`this ${what}`} onRetry={load} /> : <Loading context="games" compact />}
      </div>
    );
  }
  const { it } = d;
  const next = encodeURIComponent(pathname + search);
  const typed = !d.signed_in || (d.guest && (renaming || !d.name));      // says a name here; an account has one
  const member = !!groupId;

  async function act(fn, sorry) {
    setBusy(true);
    const got = await run(fn, sorry);
    setBusy(false);
    if (!got) return;
    clearCache();
    if (got.user) setUser?.(got.user);
    onIn();
  }
  const go = e => {
    e?.preventDefault();
    act(() => send(`${apiBase}/api/way-in`, "POST", { kind, id: Number(id), k, ...(typed ? { name } : {}) }), "Couldn't let you in. Try again.");
  };

  const discord = providers?.discord && (
    <a className="btn btn-discord btn-block" href={`${apiBase}/api/auth/discord/start?next=${next}`}>Sign in with Discord</a>
  );
  const from = it && (it.lobby ? (it.by ? `Started by ${it.by}` : "With friends") : it.club);
  return (
    <div className="page way-in">
      <PageHeader title={it ? it.title : Title} back={{ to: "/play", label: "Play" }} meta={it ? [{ label: Title, gold: true }, { label: from }] : null} />
      <ComeIn servers={d.servers} apiBase={apiBase} onIn={async () => { await refreshGroups?.(); onIn(); load(); }} />
      {it ? (
        <Panel tone={d.servers.length ? undefined : "gold"} className="way-in-name" title={d.servers.length ? "Or as a guest" : typed ? "What should people call you?" : `Go on as ${d.name}`}>
          <form onSubmit={go}>
            {typed && <input className="share-input" value={name} maxLength={40} autoComplete="nickname" placeholder="A name or a nickname" aria-label="Your name"
                             onChange={e => setName(e.target.value)} required />}
            <button className="btn btn-primary" disabled={busy || (typed && !name.trim())}>{busy ? "One second…" : GO[kind]}</button>
          </form>
          <ActionError>{error}</ActionError>
          {!typed && d.guest && <button type="button" className="linkish" onClick={() => { setName(d.name); setRenaming(true); }}>Use another name</button>}
          <p className="ui-hint">{d.signed_in && !d.guest ? "People here see your name." : "No account needed. It's kept in this browser, and an email or Discord keeps it for good."}
            {it.stake > 0 && !it.lobby && " This one has kernels on it, so its seats are for the club's members: you can watch."}</p>
        </Panel>
      ) : (
        <Panel tone="plain" className="way-in-closed">
          <p>{d.servers.length > 0 ? `Then this ${what} opens, if it's that club's.` : member ? `That ${what} isn't here. It may be over, or between other people.` : `This ${what} is for a club's members, or for people it was sent to.`}</p>
          {d.asked.length > 0 && <p>You've asked to join {d.asked.join(" and ")}. Somebody who runs it says yes or no.</p>}
          <ActionError>{error}</ActionError>
        </Panel>
      )}
      {(!d.signed_in || d.guest) && (
        <Panel tone="plain" className="way-in-sign" title={it?.lobby ? "Have an account?" : "In the club?"} kicker>
          {!it?.lobby && <p>Signing in keeps your kernels and your place on the board. Here from Discord? The button under the post there does it too, with nothing to sign up for.</p>}
          <div className="way-in-ways">
            {discord}
            <Link className="btn btn-block" to={`/signin?next=${next}`}>{discord ? "Sign in with an email" : "Sign in"}</Link>
          </div>
        </Panel>
      )}
      {d.signed_in && !d.guest && !it && !d.servers.length && !member && (
        <p className="ui-hint">{user?.discord_linked ? <>In the club's Discord server? Press the button under the post there. </>
          : <><Link to="/me?tab=settings&page=account">Connect Discord</Link> if you're in the club's server. </>}<Link to="/groups">Find or start a club</Link></p>
      )}
      <p className="way-in-else"><Link className="ui-section-link" to="/play"><Icon name="games" size={16} /> Games and puzzles for anybody</Link></p>
    </div>
  );
}
