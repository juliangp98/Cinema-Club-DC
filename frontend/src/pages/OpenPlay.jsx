import { Link } from "react-router-dom";
import { useJson } from "../api";
import PuzzlesPage, { PUZZLE_PAGES } from "../components/Puzzles";
import { Game } from "../components/QuizGames";
import Loading, { LoadError } from "../ui/Loading";
import PageHeader from "../ui/PageHeader";
import Panel from "../ui/Panel";

// Play for anybody who isn't in a club, signed in or not (backend/visitors.py): the film games, with the same rounds for
// everyone, and the puzzles on top. Nothing's asked first. Kernels, bingo, polls and challenges are a club's, and there's a way there underneath.
// `focus`: the game an address was for (/play/trivia, /play/games/higher-lower), first in line. `puzzle`: one of the puzzles by itself (/play/puzzles/grid).
export default function OpenPlay({ user, apiBase, focus = null, puzzle = null }) {
  const { data, error, reload } = useJson(`${apiBase}/api/open`);
  const games = data?.games || [];
  const first = focus && games.some(g => g.kind === focus) ? focus : null;
  return (
    <div className="page play-page open-play">
      <PageHeader title="Play" />
      <p className="open-lead">Film games for anybody, no account needed. One puzzle a day, the same for everyone, and more of everything whenever you like.</p>
      {!data ? (error ? <LoadError what="the games" onRetry={reload} /> : <Loading context="games" compact />)
        : !games.length ? <p className="ui-note">The games are only open to club members right now.</p>
        : (
          <>
            <PuzzlesPage apiBase={apiBase} game={puzzle} />
            {!PUZZLE_PAGES[puzzle] && <div className="quiz-games open-games">
              {[...games].sort((a, b) => (b.kind === first) - (a.kind === first)).map(g => <Game key={g.kind} g={g} apiBase={apiBase} open />)}
            </div>}
          </>
        )}
      <Panel tone="callout" className="open-join" title="Play with your club"
             actions={user && !user.is_guest ? <Link className="btn btn-primary" to="/groups">Find or start a club</Link>
               : <Link className="btn btn-primary" to="/signin?next=%2Fplay">Sign in</Link>}>
        <p>In a club your games earn kernels and keep your records. There's bingo, polls, challenges and tournaments, too.</p>
      </Panel>
    </div>
  );
}
