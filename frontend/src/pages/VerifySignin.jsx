import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { takeNext } from "../afterSignIn";
import { send } from "../api";
import { joinPath } from "../joinAsk";
import { SITE_NAME } from "../site";

// Landing page for emailed sign-in links (/auth/verify?token=...). The token is
// redeemed on an explicit click rather than on page load: some mail providers
// open links in advance to scan them, which would use up a one-time link
// before the person ever sees it. `join`: it was asked for from a club's invite, so
// that's where it goes on to (JoinPage). Whoever typed the address in may be
// somebody else, so nothing is asked in their name until they press it there.
export default function VerifySignin({ apiBase, onLogin }) {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const navigate = useNavigate();
  const [error, setError] = useState(token ? "" : "This link is missing its sign-in code. Request a new one.");
  const [loading, setLoading] = useState(false);

  async function handleContinue() {
    setLoading(true);
    setError("");
    try {
      const d = await send(`${apiBase}/api/auth/verify`, "POST", { token });
      onLogin(d.user);
      const back = takeNext();
      if (d.join) navigate(joinPath(d.join), { replace: true });
      else navigate(back || "/", { replace: true });
    } catch (e) {
      setError(e.status ? e.data?.error || "Could not sign you in" : "Could not connect to server");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-box">
        <span className="auth-logo">{SITE_NAME.toUpperCase()}</span>
        <p className="auth-subtitle">Sign In</p>
        {error ? (
          <>
            <div className="auth-error" role="alert">{error}</div>
            <button className="btn btn-primary btn-block btn-lg" type="button" onClick={() => navigate("/", { replace: true })}>
              Back to sign in
            </button>
          </>
        ) : (
          <>
            <p className="auth-note">You're one step away. Continue to finish signing in on this device.{params.has("join") && " Then you'll see the club you were invited to, and can ask to join."}</p>
            <button className="btn btn-primary btn-block btn-lg" type="button" onClick={handleContinue} disabled={loading} autoFocus>
              {loading ? "..." : "Continue"}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
