import { useState } from "react";
import { SectionTitle } from "../ui/PageHeader";
import { StatShare } from "../ui/DiscordShare";
import StatStub from "../ui/StatStub";
import { useList } from "./listParts";

// What someone's films add up to, a few to start with: yours over your stubs, a member's over
// their lists. With nothing worth saying (or if it can't be read) there's nothing here,
// title and all: it's an extra. `me`: who's looking. `refreshKey`: count again.
export default function StatStubs({ userId, apiBase, groupId, me, title, refreshKey = 0 }) {
  const [all, setAll] = useState(false);
  const { data } = useList(groupId ? `${apiBase}/api/users/${userId}/tidbits?group_id=${groupId}` : null, refreshKey);
  if (!data?.length) return null;
  const shown = all ? data : data.filter(s => !s.more);
  return (
    <>
      {title && <SectionTitle>{title}</SectionTitle>}
      <ul className="ticket-list stat-stubs" aria-label={title || "What your films add up to"}>
        {shown.map(s => <StatStub key={s.name} stat={s} action={s.share && <StatShare stat={s} {...{ apiBase, groupId, me }} />} />)}
      </ul>
      {shown.length < data.length && <button type="button" className="btn btn-sm stats-more" onClick={() => setAll(true)}>See all {data.length}</button>}
    </>
  );
}
