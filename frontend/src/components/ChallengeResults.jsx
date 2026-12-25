import Avatar from "../ui/Avatar";
import Panel from "../ui/Panel";
import Poster from "../ui/Poster";

// What one player did with a question: what it paid, or what they said instead.
function Said({ user, a }) {
  const words = !a ? "didn't get to it" : a.right ? `+${a.points} 🍿${a.how ? `, ${a.how}` : ""}` : a.timeout ? "ran out of time" : a.said ? `said ${a.said}` : "missed it";
  return (
    <li className={a?.right ? "right" : ""}>
      <Avatar user={user} size={22} />
      <span><strong>{user.name}</strong> {words}</span>
    </li>
  );
}

// A decided challenge, game by game and question by question (challenge_results.py): the
// film, what was asked, the right answer, and what everyone said, those who got it first.
export default function ChallengeResults({ challenge: c }) {
  const players = c.players.filter(p => ["finished", "forfeit"].includes(p.status));
  const name = id => players.find(p => p.user.id === id)?.user.name;
  return c.results.map(game => (
    <Panel key={game.round} as="div" tone="plain" className="ch-results" title={`${c.gauntlet ? `Game ${game.round + 1}: ` : ""}${game.label}`}
           hint={game.winners.length ? `Won by ${game.winners.map(name).join(" and ")}` : "Nobody scored"}>
      <ol className="ch-asked">
        {game.questions.map(q => {
          const by = p => q.answers[String(p.user.id)];
          return (
            <li key={q.q} style={{ "--n": q.q }}>
              <Poster movie={q.picture} wide={56} className="ch-asked-poster" />
              <div className="ch-asked-what">
                {q.what && <span className="ch-asked-kind">{q.what}</span>}
                {q.prompt && <p>{q.prompt}</p>}
                <strong className="ch-asked-answer">{q.answer}</strong>
              </div>
              <ul className="ch-said" aria-label="Who got it">
                {[...players].sort((a, b) => Boolean(by(b)?.right) - Boolean(by(a)?.right)).map(p => <Said key={p.user.id} user={p.user} a={by(p)} />)}
              </ul>
            </li>
          );
        })}
      </ol>
    </Panel>
  ));
}
