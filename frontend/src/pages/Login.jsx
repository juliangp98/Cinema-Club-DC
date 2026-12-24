import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJson, send } from "../api";
import { joinToken } from "../joinAsk";
import { SITE_NAME } from "../site";

// `keeping`: a guest is keeping their profile (R5b) — signing up turns it into
// the account; signing in (or Discord) brings their plans to the account they have.
// On the way to a club's invite (`next`: /join/…) it says that signing in sends the
// request, and the emailed link remembers which club, whatever browser it's opened in.
export default function Login({ apiBase, next, keeping = false }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const join = joinToken(next);
  const [mode, setMode] = useState(keeping || join ? "signup" : "login"); // "login" | "signup" (most people with an invite are new)
  const [sentTo, setSentTo] = useState("");  // address a sign-in link was emailed to
  const [discordEnabled, setDiscordEnabled] = useState(false);

  useEffect(() => {
    getJson(`${apiBase}/api/auth/providers`)
      .then(d => setDiscordEnabled(!!d?.discord))
      .catch(() => {});
  }, [apiBase]);

  // Login and signup both email a one-time link; the session starts when it's
  // opened (see VerifySignin). Returns true when the link was sent.
  async function requestLink() {
    setLoading(true);
    setError("");
    const path = mode === "signup" ? "/api/auth/signup" : "/api/auth/login";
    const body = { email: email.trim().toLowerCase() };
    if (mode === "signup") body.name = name.trim();
    if (join) body.join = join;
    try {
      const d = await send(`${apiBase}${path}`, "POST", body);
      setSentTo(d.email || body.email);
      return true;
    } catch (e) {
      setError(e.status ? e.data?.error || "Something went wrong" : "Could not connect to server");
      return false;
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    if (mode === "signup" && !name.trim()) {
      setError("Please enter your name");
      return;
    }
    requestLink();
  }

  function switchMode(next) {
    setMode(next);
    setError("");
  }

  if (sentTo) {
    return (
      <div className="auth-page">
        <div className="auth-box">
          <span className="auth-logo">{SITE_NAME.toUpperCase()}</span>
          <p className="auth-subtitle">Check Your Email</p>
          <p className="auth-note">
            We sent a {mode === "signup" ? "confirmation" : "sign-in"} link to <strong>{sentTo}</strong>.
            It works once and expires in 15 minutes.
          </p>
          {error && <div className="auth-error" role="alert">{error}</div>}
          <button className="btn btn-primary btn-block btn-lg" type="button" onClick={requestLink} disabled={loading}>
            {loading ? "..." : "Resend link"}
          </button>
          <p className="auth-toggle">
            <button type="button" className="linkish" onClick={() => { setSentTo(""); setError(""); }}>
              Use a different email
            </button>
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-page">
      <div className="auth-box">
        <span className="auth-logo">{SITE_NAME.toUpperCase()}</span>
        <p className="auth-subtitle">
          {join ? "Club invite" : keeping ? "Keep Your Profile" : mode === "signup" ? "Create Your Account" : "Private Cinema Schedule"}
        </p>
        {keeping && (
          <p className="auth-note">
            Your plans, watchlist and reactions come with you. New here? Sign up. Already have an account? Sign in and
            they'll be added to it.
          </p>
        )}

        {join && <p className="auth-note">Once you're signed in, your request to join goes to whoever runs the club.</p>}

        <form onSubmit={handleSubmit}>
          {error && <div className="auth-error" role="alert">{error}</div>}
          <label className="auth-label" htmlFor="auth-email">Your Email</label>
          <input
            id="auth-email"
            autoComplete="email"
            className="auth-input"
            type="email"
            placeholder="you@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoFocus
          />
          {mode === "signup" && (
            <>
              <label className="auth-label" htmlFor="auth-name">Your Name</label>
              <input
                id="auth-name"
                autoComplete="name"
                className="auth-input"
                type="text"
                placeholder="Display name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </>
          )}
          <button className="btn btn-primary btn-block btn-lg" type="submit" disabled={loading}>
            {loading ? "..." : "Email me a link"}
          </button>
          {discordEnabled && (
            <>
              <div className="auth-or">or</div>
              {/* Signs in, or creates an account for Discord members — no separate sign-up. */}
              <a className="btn btn-discord btn-block btn-lg" href={`${apiBase}/api/auth/discord/start${next && next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`}>
                Sign in with Discord
              </a>
            </>
          )}
          <p className="auth-toggle">
            {mode === "signup" ? "Already have an account? " : "New here? "}
            <button
              type="button"
              className="linkish"
              onClick={() => switchMode(mode === "signup" ? "login" : "signup")}
            >
              {mode === "signup" ? "Log in" : "Sign up"}
            </button>
          </p>
        </form>
        {/* What's playing is open to everyone (R5a). */}
        <Link className="auth-browse" to="/">{keeping ? "‹ Not now" : "‹ Keep browsing without signing in"}</Link>
      </div>
    </div>
  );
}
