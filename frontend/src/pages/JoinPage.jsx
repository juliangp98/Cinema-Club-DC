import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { send, useEditable, useJson } from "../api";
import { monthDay } from "../dates";
import { joinPath, rememberAsk, takeAsk } from "../joinAsk";
import usePageMeta from "../seo";
import { SITE_NAME } from "../site";
import { ClubBadge } from "../ui/Avatar";

// A member's invite link (/join/:token): the club's name and picture, and who sent it. Somebody signed in asks to
// join with a press; anybody else signs in or makes an account first (a guest's plans come along), and that sends
// it. Coming back, it says how it went: they've asked, not this time, or they're in. A link that's stopped says so
// and nothing about the club. (An emailed invite is InvitePage: the club has said yes already.)
export default function JoinPage({ user, setGroupId, apiBase }) {
  const { token } = useParams();
  const navigate = useNavigate(), { state } = useLocation();
  const url = `${apiBase}/api/join/${encodeURIComponent(token)}`;
  const [d, setD, lost] = useEditable(url);
  const { data: providers } = useJson(`${apiBase}/api/auth/providers`);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [justAsked, setJustAsked] = useState(false);
  const tried = useRef(false);
  usePageMeta(() => ({ title: "Club invite", noindex: true, path: "/join" }), []);
  const you = d?.you;

  async function ask() {
    setBusy(true);
    setError("");
    try {
      setD(await send(url));
      setJustAsked(true);
    } catch (e) {
      setError(e.data?.error || "Couldn't reach the server. Try again.");
    } finally { setBusy(false); }
  }
  // Back from signing in, having pressed Ask (here, or in the email's link): that sends it.
  useEffect(() => {
    if (tried.current || !you) return;
    tried.current = true;
    const pressed = takeAsk(token);
    if (you.status === "new" && (pressed || state?.ask)) ask();
  }, [you]);   // eslint-disable-line react-hooks/exhaustive-deps

  const next = encodeURIComponent(joinPath(token));
  const open = () => { setGroupId(you.group_id); navigate("/club", { replace: true }); };
  const elsewhere = <Link className="btn btn-block btn-lg" to="/">See what's playing</Link>;
  return (
    <div className="auth-page">
      <div className="auth-box">
        <span className="auth-logo">{SITE_NAME.toUpperCase()}</span>
        <p className="auth-subtitle">Club invite</p>
        {lost && !d && (<>
          <p className="auth-note" role="alert">{lost.data?.error || "Couldn't load this invite. Try again."}</p>
          {elsewhere}
        </>)}
        {d && <p className="auth-club"><ClubBadge group={d.club} size={56} /><strong>{d.club.name}</strong></p>}
        {error && <div className="auth-error" role="alert">{error}</div>}
        {d && !you && (<>
          <p className="auth-note">{d.by} asked you along. {user?.is_guest ? "Keep your profile with an email or Discord to ask to join: your plans come with you." : "Sign in or make an account to ask to join."} You're
            in once somebody who runs the club says yes.</p>
          {providers?.discord && (<>
            <a className="btn btn-discord btn-block btn-lg" href={`${apiBase}/api/auth/discord/start?next=${next}`} onClick={() => rememberAsk(token)}>Ask with Discord</a>
            <div className="auth-or">or</div>
          </>)}
          <Link className="btn btn-primary btn-block btn-lg" to={`/signin?next=${next}`} onClick={() => rememberAsk(token)}>Ask with an email</Link>
          <Link className="auth-browse" to="/">‹ Not now</Link>
        </>)}
        {you?.status === "new" && (<>
          <p className="auth-note">{d.by} asked you along. {you.straight_in ? "The club knows you already, so you're in as soon as you say so." : "You're in once somebody who runs the club says yes."}{" "}
            They'll see you as {user.name}.</p>
          <button type="button" className="btn btn-primary btn-block btn-lg" disabled={busy} onClick={ask}>{busy ? "Asking…" : you.straight_in ? "Join the club" : "Ask to join"}</button>
          <Link className="auth-browse" to="/">‹ Not now</Link>
        </>)}
        {you?.status === "asked" && (<>
          <p className="auth-note" role="status">{justAsked
            ? <><strong>You've asked to join, {user.name}.</strong> Somebody who runs the club says yes or no.</>
            : <><strong>You've asked.</strong> Somebody will say yes or no.</>}{" "}
            {you.email ? "You'll get an email if it's a yes." : "Look here, or on your Clubs page, to see how it went."}</p>
          {elsewhere}
        </>)}
        {you?.status === "no" && (<>
          <p className="auth-note" role="status"><strong>Not this time.</strong> You can ask again from {monthDay(you.again).replace(" ", "\u00a0")}.</p>
          {elsewhere}
        </>)}
        {you?.status === "in" && (<>
          <p className="auth-note" role="status"><strong>{justAsked ? "You're in." : "You're in already."}</strong></p>
          <button type="button" className="btn btn-primary btn-block btn-lg" onClick={open}>Open the club</button>
        </>)}
      </div>
    </div>
  );
}
