import { Link } from "react-router-dom";
import { useJson } from "../api";
import { Segmented } from "../ui/TicketRow";
import { SettingRow, SettingsGroup, SwitchRow } from "../ui/Settings";
import { CLUB_SETTINGS, settingsPath } from "../settingsPages";
import { count } from "../names";
import AnswersToCheck from "./AnswersToCheck";
import EmojiPuzzles from "./EmojiPuzzles";
import { QUIZ_GAMES } from "./QuizGames";
import { PuzzleRotation, QuestionKinds, useRotation } from "./Rotation";

// Club settings → Games: which ones are on, each with its own choices under it while it is. The bot has the same switches
// (backend/game_switches.py). What they post in Discord is on What the bot posts.

// Where trivia's films come from (R15, film_pool.SOURCES).
const TRIVIA_SOURCES = [{ status: "local", label: "Our showings" }, { status: "tmdb", label: "Well-known films" },
                        { status: "both", label: "Both" }];
const STAKES = [0, 5, 10, 25, 50].map(n => ({ status: String(n), label: n ? `${n} 🍿` : "None" }));

// For the front: "On: question of the day, bingo, challenges and 4 quiz games".
export function gamesNow(group) {
  const quizzes = QUIZ_GAMES.filter(q => group.quizzes?.[q.key]).length;
  const on = [group.puzzle_enabled && "the puzzles", group.trivia?.enabled && "question of the day", group.trivia?.anytime && !group.trivia?.enabled && "trivia", group.bingo?.enabled && "bingo",
              group.challenges?.enabled && "challenges", quizzes > 0 && count(quizzes, "quiz game")].filter(Boolean);
  if (!on.length) return "None on yet";
  return `On: ${on.length > 1 ? `${on.slice(0, -1).join(", ")} and ${on.at(-1)}` : on[0]}`;
}

export default function ClubGames({ group, apiBase, club }) {
  const { run, update, set } = club;
  const { trivia = {}, bingo = {}, challenges = {}, quizzes = {} } = group;
  const rotation = useRotation(group, apiBase, club);
  const visitors = useJson(`${apiBase}/api/open/played?group_id=${group.id}`).data?.played;      // (only the home club's admins are told)
  return (
    <>
      <p className="ui-hint ui-settings-intro">Each is off until you turn it on. What they post in Discord is under <Link to={settingsPath(CLUB_SETTINGS, "posts")}>What
        the bot posts</Link>, and members choose their own reminders in their Alerts.</p>
      {visitors && <p className="ui-hint ui-settings-intro">People who aren&apos;t in a club can play the film games too: {visitors.started
        ? `${count(visitors.started, "round")} this week, ${visitors.finished} of them finished` : "none this week"}.</p>}
      <AnswersToCheck apiBase={apiBase} slug={group.slug} />
      <SettingsGroup title="Puzzles">
        <SwitchRow label="Puzzles" checked={!!group.puzzle_enabled} onChange={set("puzzle_enabled")}
                   hint="One a day, the same for everybody, and all seven games any time. The day's pays up to 5 kernels, and the others together up to 5 a day. The question of the day's post in Discord has a button for it." />
        {group.puzzle_enabled && <PuzzleRotation group={group} rotation={rotation} />}
      </SettingsGroup>
      <SettingsGroup title="Trivia">
        <SwitchRow label="Question of the day" checked={!!trivia.enabled} onChange={set("trivia_enabled")}
                   hint="One a day, the same for everyone, about films and classic quotes, or from a quiz game that's on. A right answer is worth 1, 2 or 3 kernels." />
        {trivia.enabled && <QuestionKinds rotation={rotation} />}
        <SwitchRow label="Trivia anytime" checked={!!trivia.anytime} onChange={set("trivia_anytime")}
                   hint="More questions whenever members like, on Play or with /play in Discord. A kernel each (2 if it's hard), up to 5 a day." />
        {(trivia.enabled || trivia.anytime) && (
          <SettingRow stack label="Trivia's films" hint="Our showings: films that have played at the club's theatres. Well-known films: TMDB's 5,000 most-voted.">
            <Segmented label="Trivia's films" options={TRIVIA_SOURCES} value={trivia.source || "both"} onChange={v => v && run(() => update({ trivia_source: v }))} />
          </SettingRow>
        )}
      </SettingsGroup>
      <SettingsGroup title="Bingo">
        <SwitchRow label="Bingo" checked={!!bingo.enabled} onChange={set("bingo_enabled")}
                   hint="One card a month for the whole club, filled in by check-ins. The first line is 5 kernels, the full card 15 more." />
        {bingo.enabled && (
          <SwitchRow label="Count Letterboxd diaries" checked={!!bingo.home} onChange={set("bingo_home")}
                     hint="Films members log that month fill the film squares, for those who've connected Letterboxd. A line that needs one is 3 kernels, the card 10." />
        )}
      </SettingsGroup>
      <SettingsGroup title="Quiz games">
        {QUIZ_GAMES.map(q => (
          <SwitchRow key={q.key} label={q.label} hint={q.hint} checked={!!quizzes[q.key]} onChange={v => run(() => update({ quizzes: { [q.key]: v } }))} />
        ))}
        {quizzes.emoji && (<>
          <SwitchRow label="Puzzles need approval" checked={!!group.emoji_approval} onChange={set("emoji_approval")}
                     hint="An AI writes Emoji plot's puzzles. On: only the ones an organizer or admin says yes to come up here. The ones members suggest always wait for a yes. Whoever checks them sees the answers." />
          <EmojiPuzzles key={group.emoji_approval ? "on" : "off"} apiBase={apiBase} slug={group.slug} />
        </>)}
      </SettingsGroup>
      <SettingsGroup title="Challenges">
        <SwitchRow label="Challenges" checked={!!challenges.enabled} onChange={set("challenges_enabled")}
                   hint="Members play each other in the games that are on, one game, a gauntlet or a tournament. Everyone gets the same questions, and the winner takes the pot." />
        {challenges.enabled && (<>
          <SettingRow stack label="Most a player can stake" hint="Everyone in a challenge puts in the same, from nothing up to this.">
            <Segmented label="Most a player can stake" options={STAKES} value={String(challenges.max_stake ?? 10)}
                       onChange={v => v != null && run(() => update({ challenge_max_stake: Number(v) }))} />
          </SettingRow>
          <SwitchRow label="Members can back a player" checked={challenges.backing !== false} onChange={set("challenge_backing")}
                     hint="In challenges the club can see: 1 to 10 kernels on who'll win, until the first player finishes." />
        </>)}
      </SettingsGroup>
    </>
  );
}
