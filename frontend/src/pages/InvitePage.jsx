import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { send, useJson } from "../api";
import { SITE_NAME } from "../site";
import { ClubBadge } from "../ui/Avatar";

// An emailed club invite (/invite/:token): the club, and yes. Signed in here:
// that account joins. Otherwise a name makes the account the invite was sent
// to (a guest's plans come along). An old or used link says what to do instead.
export default function InvitePage({ user, onLogin, setGroupId, apiBase }) {
  const { token } = useParams();
  const navigate = useNavigate();
  const { data, error: gone } = useJson(`${apiBase}/api/auth/invite/${encodeURIComponent(token)}`);
  const [name, setName] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const member = user && !user.is_guest;

  async function accept(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const d = await send(`${apiBase}/api/auth/accept-invite`, "POST", { token, name: name.trim() });
      onLogin(d.user);
      setGroupId(d.group_id);
      navigate("/club", { replace: true });
    } catch (err) {
      setError({ text: err.data?.error || "Couldn't reach the server. Try again.", code: err.data?.code });
      setSaving(false);
    }
  }

  const problem = error || (gone && { text: gone.data?.error || "Couldn't load this invite. Try again.", code: gone.data?.code });
  const over = ["expired", "sign_in"].includes(problem?.code);
  return (
    <div className="auth-page">
      <div className="auth-box">
        <span className="auth-logo">{SITE_NAME.toUpperCase()}</span>
        <p className="auth-subtitle">Club invite</p>
        {problem && <div className="auth-error" role="alert">{problem.text}</div>}
        {over ? (
          <Link className="btn btn-primary btn-block btn-lg" to={member ? "/groups" : "/signin?next=%2Fgroups"}>
            {member ? "Your clubs" : "Sign in or sign up"}
          </Link>
        ) : data?.club && (
          <form onSubmit={accept}>
            <p className="auth-club"><ClubBadge group={data.club} size={56} /><strong>{data.club.name}</strong></p>
            {member ? <p className="auth-note">You'll join as {user.name}.</p> : (
              <>
                <label className="auth-label" htmlFor="invite-name">Your name</label>
                <input id="invite-name" className="auth-input" placeholder="What the club sees" value={name} maxLength={100}
                       onChange={e => setName(e.target.value)} required autoFocus />
              </>
            )}
            <button className="btn btn-primary btn-block btn-lg" disabled={saving}>{saving ? "Joining…" : "Join the club"}</button>
            {!member && <p className="auth-toggle">Have an account? <Link to={`/signin?next=${encodeURIComponent(`/invite/${token}`)}`}>Sign in first</Link></p>}
          </form>
        )}
        <Link className="auth-browse" to="/">‹ Not now</Link>
      </div>
    </div>
  );
}
