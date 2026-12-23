import { send } from "../api";

// "Is this Letterboxd yours?", after a club admin connected one for you: in
// Settings and in the bell. Your answer always wins, and you can change it later
// in Settings.
export const answerOwner = (apiBase, mine) => send(`${apiBase}/api/me/letterboxd/owner`, "POST", { mine });

export default function LetterboxdOwner({ onAnswer, busy }) {
  return (
    <>
      <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => onAnswer(true)}>It's mine</button>
      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAnswer(false)}>Not my account</button>
    </>
  );
}
