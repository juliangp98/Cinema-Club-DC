import { useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { send, useJson } from "../api";
import { count } from "../names";
import PageHeader, { BackLink } from "../ui/PageHeader";
import Panel from "../ui/Panel";
import Loading, { LoadError } from "../ui/Loading";
import ActionError, { useAction } from "../ui/ActionError";
import { askFirst } from "../ui/ask";
import { SITE_NAME } from "../site";
import usePageMeta from "../seo";

const HERE = "/delete-account";
const SETTINGS = "/me?tab=settings&page=account";
const DISCORD = `/api/auth/discord/start?mode=sure&next=${encodeURIComponent(HERE)}`;
const names = list => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`);

// The button in the email (/delete-account?token=…). Pressed, not done on load: some mail providers open links to look at them.
function FromEmail({ token, apiBase, onLogin, onDone }) {
  const [error, run] = useAction();
  const confirm = () => run(async () => {
    const d = await send(`${apiBase}/api/auth/leaving`, "POST", { token });
    onLogin(d.user);
    onDone();
  }, "Couldn't reach the server. Try again.");
  return (
    <Panel title="Is it you?" actions={error ? <Link className="btn" to={HERE} replace>Ask for a new link</Link>
      : <button type="button" className="btn btn-primary" onClick={confirm}>It&apos;s me</button>}>
      <p className="ui-hint">This confirms who you are. Nothing is deleted yet.</p>
      <ActionError>{error}</ActionError>
    </Panel>
  );
}

function Confirm({ how, apiBase }) {
  const [error, run] = useAction();
  const [sent, setSent] = useState(""), [busy, setBusy] = useState(false);
  async function email() {
    setBusy(true);
    const ok = await run(async () => setSent((await send(`${apiBase}/api/me/leaving/email`, "POST", {})).email), "Couldn't send the email. Try again.");
    if (!ok) setBusy(false);
  }
  if (sent) return <Panel title="Check your email" tone="gold"><p className="ui-hint">The link we sent to {sent} works once, for 15 minutes. Nothing is deleted until you press Delete on the page it opens.</p></Panel>;
  return (
    <Panel title="First, confirm it's you" actions={<>
      {how.email && <button type="button" className="btn btn-primary" disabled={busy} onClick={email}>Email me a link</button>}
      {how.discord && <a className={`btn${how.email ? "" : " btn-primary"}`} href={`${apiBase}${DISCORD}`}>Confirm with Discord</a>}
    </>}>
      {how.email || how.discord ? <p className="ui-hint">Then you can delete it. It&apos;s done at once, and it can&apos;t be undone.</p>
        : <p className="ui-hint">This account has no email and no Discord to confirm it with, so ask whoever runs {SITE_NAME}.</p>}
      <ActionError>{error}</ActionError>
    </Panel>
  );
}

// Deleting your account (backend/leaving.py): what goes, what stays, that it's you, and then the button.
export default function DeleteAccount({ user, apiBase, onLogin, onGone }) {
  usePageMeta(() => ({ title: "Delete my account", noindex: true }), []);
  const [params, setParams] = useSearchParams();
  const token = params.get("token");
  const member = user && !user.is_guest;
  const { data, error, reload } = useJson(member && !token ? `${apiBase}/api/me/leaving` : null);
  const [failed, run] = useAction(), [busy, setBusy] = useState(false);
  const [gone, setGone] = useState(false);

  const page = children => (
    <div className="page delete-account">
      {!gone && <BackLink fallback={{ to: SETTINGS, label: "Settings" }} />}
      <PageHeader title={gone ? "Your account is deleted" : "Delete my account"} />
      {children}
    </div>
  );
  if (gone) return page(<><p className="ui-note">Thanks for the films. What&apos;s playing is still here for anybody.</p><Link className="btn btn-primary" to="/">Go to Discover</Link></>);
  if (token) return page(<FromEmail token={token} apiBase={apiBase} onLogin={onLogin} onDone={() => setParams({}, { replace: true })} />);
  if (!member) return <Navigate to={`/signin?next=${encodeURIComponent(HERE)}`} replace />;
  if (!data) return page(error ? <LoadError what="your account" onRetry={reload} /> : <Loading compact />);

  async function forGood() {
    if (!(await askFirst("Delete your account for good?", { yes: "Delete it", no: "Keep it", danger: true, detail: "It can't be undone." }))) return;
    setBusy(true);
    const ok = await run(async () => {
      await send(`${apiBase}/api/me`, "DELETE");
      setGone(true);
      onGone();
    }, "Couldn't delete it. Try again.");
    if (!ok) setBusy(false);
  }
  const own = [data.films && count(data.films, "film"), data.comments && count(data.comments, "comment")].filter(Boolean);
  return page(
    <>
      <Panel title="What goes">
        <ul className="ui-bullets">
          <li>Your name, email and photo, and your Discord and Letterboxd connections.</li>
          <li>Everything you&apos;ve logged and written{own.length > 0 && <> ({own.join(", ")})</>}, with your ratings and reviews.</li>
          <li>Your plans, watchlist, alerts, bingo cards and kernels. Kernels you gave to other people stay theirs.</li>
          <li>Posts about you by CinemaBot, like your stats and your month.</li>
        </ul>
      </Panel>
      <Panel title="What stays, without your name">
        <ul className="ui-bullets">
          <li>Polls and tournaments you started, and games you finished against somebody. They say “A former member”.</li>
          <li>Results the bot has already posted in a Discord channel. What you typed in Discord yourself is yours to delete there.</li>
        </ul>
      </Panel>
      {data.clubs.length > 0 ? (
        <Panel title="Your club needs an admin first" tone="gold" actions={<Link className="btn btn-primary" to="/club?tab=members">Members</Link>}>
          <p className="ui-hint">You&apos;re the only admin of {names(data.clubs.map(c => c.name))}. Make somebody else an admin, or delete the club in its settings, and come back.</p>
        </Panel>
      ) : data.sure ? (
        <Panel title="It's you" actions={<button type="button" className="btn btn-danger" disabled={busy} onClick={forGood}>Delete my account</button>}>
          <p className="ui-hint">Once it&apos;s deleted, it can&apos;t be brought back. You&apos;re welcome to start again with a new one.</p>
          <ActionError>{failed}</ActionError>
        </Panel>
      ) : <Confirm how={data.confirm} apiBase={apiBase} />}
    </>
  );
}
