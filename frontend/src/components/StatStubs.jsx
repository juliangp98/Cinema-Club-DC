import { useState } from "react";
import { SectionTitle } from "../ui/PageHeader";
import { StatShare } from "../ui/DiscordShare";
import StatStub from "../ui/StatStub";
import { useList } from "./listParts";
import PersonRecap from "./PersonRecap";

// What someone's films add up to, a few to start with: yours over your stubs, a member's over
// their lists. With nothing worth saying (or if it can't be read) there's nothing here,
// title and all: it's an extra. `me`: who's looking. `refreshKey`: count again. `month`: what the
// button that opens their month on a card says (`name`: whose it is), if there's one to open.
export default function StatStubs({ userId, apiBase, groupId, me, title, month, name, refreshKey = 0 }) {
  const [all, setAll] = useState(false), [card, setCard] = useState(false);
  const { data } = useList(groupId ? `${apiBase}/api/users/${userId}/tidbits?group_id=${groupId}` : null, refreshKey);
  const opens = groupId && month;
  if (!data?.length && !opens) return null;
  const shown = all ? data || [] : (data || []).filter(s => !s.more);
  return (
    <>
      {title && <SectionTitle link={opens ? { onClick: () => setCard(true), label: month } : null}>{title}</SectionTitle>}
      {shown.length > 0 && <ul className="ticket-list stat-stubs" aria-label={title}>
        {shown.map(s => <StatStub key={s.name} stat={s} action={s.share && <StatShare stat={s} {...{ apiBase, groupId, me }} />} />)}
      </ul>}
      {data?.length === 0 && <p className="ui-hint stats-none">Nothing to say yet.{userId === me && " A few more films and there will be."}</p>}
      {card && <PersonRecap {...{ userId, name, me, apiBase, groupId }} onClose={() => setCard(false)} />}
      {shown.length < data?.length && <button type="button" className="btn btn-sm stats-more" onClick={() => setAll(true)}>See all {data.length}</button>}
    </>
  );
}
