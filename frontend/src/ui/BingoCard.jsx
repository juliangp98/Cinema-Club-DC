import { Link } from "react-router-dom";
import { runsClub } from "../roles";
import { useJson } from "../api";
import BingoGrid from "./BingoGrid";
import { BingoShare } from "./DiscordShare";
import { CardState } from "./Loading";
import Panel from "./Panel";
import ShareResult from "./ShareResult";

// Repertory bingo (R10e): this month's club card, filled in from your
// check-ins — only once a club organizer or admin turns bingo on (they see where
// to do that; everyone else sees nothing).
export default function BingoCard({ apiBase, groupId, role, me, offNote = false }) {
  const { data, error, reload } = useJson(`${apiBase}/api/bingo?group_id=${groupId}`);
  if (!data) return <CardState what="the bingo card" error={error} onRetry={reload} />;
  if (!data.enabled) {
    return runsClub(role) ? (
      <p className="ui-note">Repertory bingo is off for the club. <Link to="/club?tab=settings&page=games">Turn it on in Club settings</Link></p>
    ) : offNote ? <p className="ui-note">Repertory bingo isn't on in this club yet. A club organizer or admin can turn it on.</p> : null;
  }
  const status = data.full ? "Full card!" : data.line ? "Bingo! Now fill the whole card" : `${data.filled} of 8. Any line of 3 is bingo`;
  return (
    <Panel tone="gold" className="bingo-card" aria-labelledby="bingo-title" titleId="bingo-title"
           title={`Repertory bingo for ${data.month_label}`} hint={status}
           aside={data.filled > 0 && <BingoShare card={data} me={me} apiBase={apiBase} groupId={groupId} />}>
      <BingoGrid squares={data.squares} />
      <ShareResult send={data.send} picture={data.share ? `${apiBase}${data.share.picture}` : null} />
      <p className="ui-hint">
        Fills in by itself when you check in ("Went") to a screening this month. First line +{data.rules.line} 🍿,
        the full card +{data.rules.full} 🍿{data.kernels ? `. You've earned ${data.kernels}` : ""}.
        {data.rules.home && <> Films in your Letterboxd diary this month fill the film squares too (era, genre, length,
          language, your watchlist). A line that needs one is +{data.rules.home_line}, the full card +{data.rules.home_full}.</>}
      </p>
    </Panel>
  );
}
