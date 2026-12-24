import { SectionTitle } from "../ui/PageHeader";
import StatStub from "../ui/StatStub";
import { useList } from "./listParts";

// What someone's films add up to, a few at most: yours over your stubs, a member's over
// their lists. With nothing worth saying (or if it can't be read) there's nothing here,
// title and all: it's an extra. `refreshKey`: count again.
export default function StatStubs({ userId, apiBase, groupId, title, refreshKey = 0 }) {
  const { data } = useList(groupId ? `${apiBase}/api/users/${userId}/tidbits?group_id=${groupId}` : null, refreshKey);
  if (!data?.length) return null;
  return (
    <>
      {title && <SectionTitle>{title}</SectionTitle>}
      <ul className="ticket-list stat-stubs" aria-label={title || "What your films add up to"}>{data.map(s => <StatStub key={s.name} stat={s} />)}</ul>
    </>
  );
}
