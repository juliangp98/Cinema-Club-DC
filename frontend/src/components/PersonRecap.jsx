import { RecapShare } from "../ui/DiscordShare";
import CardSheet from "./CardSheet";

// Somebody's own month or year on a card (backend/person_recaps.py). Yours has everything on it, to save, and to post as your club sees
// it. Anyone else's is what the club can see, and there's nothing to do with it but look.
export default function PersonRecap({ userId, name, me, apiBase, groupId, onClose }) {
  const own = userId === me, whose = own ? "Your" : `${name}'s`;
  return (
    <CardSheet label={`${whose} card`} title={whole => `${whose} ${whole ? "year" : "month"}`} url={`${apiBase}/api/users/${userId}/recap`} query={`group_id=${groupId}&`}
               says={d => [d.says, ...d.lines.map(([what, which]) => `${what}: ${which}.`)].join(" ")} nothing={d => d.says}
               note={d => d.only_you} save={own ? period => `my-${period}.png` : null} onClose={onClose}>
      {d => d.share && <RecapShare key={d.period} recap={d} me={me} apiBase={apiBase} groupId={groupId} />}
    </CardSheet>
  );
}
