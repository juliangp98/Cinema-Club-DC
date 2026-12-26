import { useState } from "react";
import { send, useEditable } from "../api";
import ActionError from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import Panel from "../ui/Panel";
import Question from "../ui/Question";

// Game posts waiting for an organizer's or admin's OK (R14): each exactly as it'll look in
// the club's Discord — the question of the day (with its answer, for checking) or the
// month's bingo card — with Post it / Try another or Reshuffle / Skip. The
// same buttons come in a Discord DM for those who take DMs.

function TriviaPreview({ post }) {
  const q = post.checked;
  return q ? (
    <>
      <Question q={q} off />
      {post.puzzle && <p className="ui-hint">Under it, a button to play today&apos;s puzzle: {post.puzzle.label}.</p>}
    </>
  ) : null;
}

function CardPreview({ post }) {
  return (
    <ul className="filter-chips">
      {(post.squares || []).map(s => <li key={s.key}><span className="chip" title={s.hint}>{s.label}</span></li>)}
    </ul>
  );
}

// Game posts for the people who run the games (R14; skipped ones R15): what's
// waiting for an OK and what was skipped but can still go up. One loader and
// one way to act, for Club settings and Play's "Running the games" panel.
export const postTitle = post => (post.kind === "trivia" ? "The question of the day" : `${post.month_label}'s bingo card`);
export const postName = post => (post.kind === "trivia" ? "Question of the day" : postTitle(post));       // on a button

export function useGamePosts(apiBase, slug) {
  const [d, setPosts, lost, reload] = useEditable(slug && `${apiBase}/api/groups/${slug}/game-posts`);
  const posts = d && { waiting: d.waiting, skipped: d.skipped || [], puzzles: d.puzzles || 0 };
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function act(post, action) {
    setBusy(true);
    setError(null);
    try {
      const now = await send(`${apiBase}/api/groups/${slug}/game-posts/${post.id}`, "POST", { action });
      setPosts(prev => {
        const rest = (list = []) => list.filter(p => p.id !== now.id);
        return { ...prev, waiting: now.status === "waiting" ? prev.waiting.map(p => (p.id === now.id ? now : p)) : rest(prev.waiting),
                 skipped: now.status === "skipped" && now.until ? [...rest(prev.skipped), now] : rest(prev.skipped) };
      });
    } catch (e) {
      setError(e.data?.error || "Couldn't do that. Try again.");
      if (e.data?.id) setPosts(prev => ({ ...prev, waiting: prev.waiting.map(p => (p.id === post.id ? e.data : p)) }));
    } finally { setBusy(false); }
  }
  return { posts, lost, reload, error, busy, act };
}

export function SkippedPosts({ skipped, busy, act }) {
  if (!skipped?.length) return null;
  return (
    <ul className="game-skipped">
      {skipped.map(post => (
        <li key={post.id}>
          <span>{postTitle(post)} <span className="ui-hint">· skipped, but it can still go up until {post.until}</span></span>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => act(post, "post")}>Post it after all</button>
        </li>
      ))}
    </ul>
  );
}

export default function GamePostsWaiting({ apiBase, slug }) {
  const { posts, lost, reload, error, busy, act } = useGamePosts(apiBase, slug);
  if (lost) return <CardState what="the posts waiting for your OK" error={lost} onRetry={reload} />;
  if (!posts || (!posts.waiting.length && !posts.skipped.length)) return null;
  return (
    <section id="game-posts" aria-labelledby="game-posts-title">
      <ActionError>{error}</ActionError>
      {posts.waiting.length > 0 && <h3 className="club-settings-sub" id="game-posts-title">Waiting for your OK</h3>}
      {posts.waiting.map(post => (
        <Panel key={post.id} tone="gold" className="game-preview" titleId={`game-post-${post.id}`}
               aria-labelledby={`game-post-${post.id}`} title={postTitle(post)}
               hint={post.kind === "trivia" ? "As it'll look in Discord, with the answer, which only you see here" : "As it'll look in Discord"}
               actions={<>
                 <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => act(post, "post")}>Post it</button>
                 {post.kind === "trivia" && (
                   <button type="button" className="btn btn-sm" disabled={busy || !post.can_swap} onClick={() => act(post, "another")}
                           title={post.can_swap ? undefined : "Someone has answered it already"}>Try another</button>
                 )}
                 {post.kind === "bingo_card" && (
                   <button type="button" className="btn btn-sm" disabled={busy} onClick={() => act(post, "reshuffle")}>Reshuffle</button>
                 )}
                 <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => act(post, "skip")}>Skip</button>
               </>}>
          {post.kind === "trivia" ? <TriviaPreview post={post} /> : <CardPreview post={post} />}
        </Panel>
      ))}
      {posts.skipped.length > 0 && <h3 className="club-settings-sub" id={posts.waiting.length ? undefined : "game-posts-title"}>Skipped</h3>}
      <SkippedPosts skipped={posts.skipped} busy={busy} act={act} />
    </section>
  );
}
