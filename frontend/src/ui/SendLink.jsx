import CopyButton from "./CopyButton";
import Icon from "./Icon";
import Panel from "./Panel";

// The link to one poll, challenge or tournament (links.py): anybody it's sent to takes part with a name, no account needed.
// `it`: the thing as the server gives it ({link, lobby}); nothing's shown where there's no link to send. In a club it's folded
// away, since most people there have the poll already; with friends, sending it is the next thing to do.
const DO = { poll: "vote", challenge: "take a seat", tournament: "take a seat" };
const says = (it, kind) => (it.lobby ? `Anybody with this link can ${DO[kind]} with just a name. No account needed.`
  : it.stake ? `Anybody with this link can follow this ${kind}, and nothing else of the club's. Its seats cost kernels, so those are for members.`
  : `Anybody with this link can ${DO[kind]} with just a name. It opens this ${kind} and nothing else of the club's.`);

export default function SendLink({ it, kind, title }) {
  if (!it.link) return null;
  const canShare = typeof navigator !== "undefined" && !!navigator.share;
  const share = () => navigator.share({ title, url: it.link }).catch(() => { /* they changed their mind */ });
  const body = (
    <>
      <p className="ui-hint">{says(it, kind)}</p>
      <div className="settings-inline send-link">
        <input className="share-input" readOnly value={it.link.replace(/^https?:\/\//, "")} aria-label="The link" onFocus={e => e.target.select()} />
        {canShare && <button type="button" className="btn btn-primary" onClick={share}><Icon name="share" size={18} /> Send</button>}
        <CopyButton text={it.link} label="Copy link" what="this link" className={`btn${canShare ? "" : " btn-primary"}`} />
      </div>
    </>
  );
  if (it.lobby) return <Panel tone="gold" className="send-link-panel" title="Send it to your friends">{body}</Panel>;
  return <details className="send-link-more"><summary><Icon name="share" size={16} /> Send it to somebody outside the club</summary>{body}</details>;
}
