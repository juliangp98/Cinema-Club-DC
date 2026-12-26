import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { safeNext } from "../afterSignIn";
import { send } from "../api";
import Loading from "../ui/Loading";
import { SITE_NAME } from "../site";

// What needs somebody signed in (or its own link): for anybody else, Play is.
const CLUBS = /^\/(polls|challenges|tournaments)\//;

// Where a link in the bot's private menu lands (/auth/discord?next=/play/trivia#<token>, bot/site_links.py). It says whose
// account it is and signs them in when they press: a link somebody else sent can't quietly make you them. Signed in as
// that person already, it goes straight on. Signed in as somebody with an email who never connected Discord, they may be one person
// with two accounts: Discord's own sign-in makes those one (never this link by itself: whoever sent it could be anybody). The token's after the #, so it isn't in any log.
export default function FromDiscord({ user, apiBase, onLogin }) {
  const [params] = useSearchParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const [token] = useState(() => hash.slice(1));
  const next = safeNext(params.get("next")) || "/play";
  const [who, setWho] = useState(null);                 // {name, handle, plans}
  const [error, setError] = useState(token ? "" : "This link is missing its code. Open the game in Discord again for a new one.");
  const [busy, setBusy] = useState(false);
  const url = `${apiBase}/api/auth/from-discord`;
  const failed = e => setError(e.status ? e.data?.error || "Couldn't sign you in." : "Couldn't connect. Try again.");

  useEffect(() => {
    window.history.replaceState(null, "", `/auth/discord?next=${encodeURIComponent(next)}`);      // and not in the address either
    if (!token) return;
    send(url, "POST", { token }).then(d => (d.you ? navigate(next, { replace: true }) : setWho(d))).catch(failed);
  }, []);

  async function go() {
    setBusy(true);
    setError("");
    try {
      const d = await send(url, "POST", { token, go: true });
      onLogin(d.user);
      navigate(next, { replace: true });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  if (!who && !error) return <Loading />;
  const other = user && !user.is_guest ? user.name : null;
  return (
    <div className="auth-page">
      <div className="auth-box">
        <span className="auth-logo">{SITE_NAME.toUpperCase()}</span>
        <p className="auth-subtitle">From Discord</p>
        {error ? (
          <>
            <div className="auth-error" role="alert">{error}</div>
            <Link className="btn btn-primary btn-block btn-lg" to={next}>{user ? "Go on" : "Play without signing in"}</Link>
            {!user && <Link className="btn btn-block" to={`/signin?next=${encodeURIComponent(next)}`}>Sign in another way</Link>}
          </>
        ) : (
          <>
            <p className="auth-note">{other ? `You're signed in here as ${other}.` : `You'll be signed in on this device${who.handle ? ` as @${who.handle} from Discord` : ""}.`}
              {who.plans && " The plans and watchlist you've made here will move to that account."}</p>
            <button className="btn btn-primary btn-block btn-lg" type="button" onClick={go} disabled={busy} autoFocus>
              {busy ? "..." : `Go on as ${who.name}`}
            </button>
            {other && user.email && !user.discord_linked && (
              <a className="btn btn-discord btn-block" href={`${apiBase}/api/auth/discord/start?mode=connect&next=${encodeURIComponent(next)}`}>Both yours? Make them one</a>
            )}
            <Link className="btn btn-block" to={other || !CLUBS.test(next) ? next : "/play"}>{other ? `Stay ${other}` : "Not you? Play without signing in"}</Link>
          </>
        )}
      </div>
    </div>
  );
}
