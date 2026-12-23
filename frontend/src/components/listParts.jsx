import { useEffect, useRef } from "react";
import { useJson } from "../api";
import { CardState } from "../ui/Loading";
import PaperTicket from "../ui/PaperTicket";

// What a member's lists share (ProfileLists.jsx and Stubs.jsx).

// One list: { data, error, reload }. What it shows stays while `refreshKey`
// (something changed elsewhere on the page) brings the fresh one.
export function useList(url, refreshKey) {
  const list = useJson(url, { keep: true });
  const { reload } = list;
  const seen = useRef(refreshKey);
  useEffect(() => {
    if (seen.current === refreshKey) return;
    seen.current = refreshKey;
    reload();
  }, [refreshKey, reload]);
  return list;
}

export function ListState({ list, empty }) {
  if (!list.data) return <CardState what="this list" error={list.error} onRetry={list.reload} />;
  return <div className="list-empty">{empty}</div>;
}

const STATUS_LABEL = { going: "Going", maybe: "Maybe", went: "Saw it" };
const theatreOf = i => ({ name: i.theatre, slug: i.theatre_slug, color: i.theatre_color });

// One screening in a list: a paper ticket in its theatre's color. Tapping it
// opens the screening's drawer.
export function ScreeningRow({ item, status, onOpen, ...rest }) {
  return <PaperTicket as="li" title={item.title} poster={item.poster_url} at={item.start_time} theatre={theatreOf(item)} format={item.format_label}
                      chip={status && (STATUS_LABEL[status] || status)} onOpen={() => onOpen(item.showtime_id)} {...rest} />;
}
