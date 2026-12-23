import { Link } from "react-router-dom";
import Menu, { MenuItem } from "./Menu";
import { CalendarIcon } from "./icons";
import { TicketDiscord } from "./DiscordShare";
import TheatreLink from "./TheatreLink";
import { AttendanceAsk } from "./AlertPrompts";
import { hasStarted, weekday, monthDay, time } from "../dates";
import { getJson } from "../api";
import ActionError, { useAction } from "./ActionError";

const RSVP = [
  { status: "going", label: "Going" },
  { status: "maybe", label: "Maybe" },
  { status: "not_going", label: "Can't go" },
];
const ATTENDED = [
  { status: "went", label: "Went" },
  { status: "missed", label: "Didn't go" },
];

const day = weekday, date = monthDay;

// What a sold-out showing says. One gone from the venue's site is "off sale":
// most likely sold out (some venues just drop a full show), still RSVP-able.
export const soldOutLabel = s => (s.off_sale ? "Off sale, likely sold out" : "Sold out");

// The standing choice for things that could happen on your behalf (sharing to
// Discord, Letterboxd check-ins): ask each time, always, or never.
export const ASK_ALWAYS_NEVER = [
  { status: "ask", label: "Ask me" },
  { status: "always", label: "Always" },
  { status: "never", label: "Never" },
];
// …where asking each time makes no sense (it happens on its own).
export const ALWAYS_NEVER = ASK_ALWAYS_NEVER.filter(o => o.status !== "ask");
// A club's posts in Discord (R14): off, an admin's OK first, or on.
export const POST_MODES = [
  { status: "never", label: "Never" },
  { status: "ask", label: "Ask first" },
  { status: "always", label: "Always" },
];
export const NEVER_ALWAYS = POST_MODES.filter(o => o.status !== "ask");

// A choice of one: pick again to clear (e.g. un-RSVP).
export function Segmented({ options, value, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(o => (
        <button
          key={o.status}
          type="button"
          className={`seg-btn seg-${o.status}${value === o.status ? " on" : ""}`}
          aria-pressed={value === o.status}
          disabled={o.disabled}
          title={o.title}
          onClick={() => onChange(value === o.status ? null : o.status)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// One screening as a ticket stub: when on the stub; where, format and
// billing in the body; RSVP (or, once it has started, Went / Didn't go),
// tickets and add-to-calendar as actions; then what to share in Discord.
// Outside a club, `rsvpNote` ({text, to?, label?}) says who sees your RSVP.
// onRsvp and onAttendance throw when it didn't save; it's said here.
export default function TicketRow({ showtime: s, apiBase, groupId, onRsvp, onAttendance, rsvpNote, showTheatre = true }) {
  const start = new Date(s.start_time);
  const started = hasStarted(s);

  const [error, run] = useAction();
  const googleCalendar = () => run(async () => {
    window.open((await getJson(`${apiBase}/api/showtimes/${s.id}/gcal-url`)).url, "_blank", "noopener");
  }, "Couldn't open Google Calendar. Try again.");

  return (
    <div className={`ticket${s.is_sold_out && !started ? " sold-out" : ""}`}>
      <div className="ticket-stub" aria-hidden="true">
        <span className="ticket-day">{day(start)}</span>
        <span className="ticket-date">{date(start)}</span>
      </div>
      <div className="ticket-body">
        <div className="ticket-head">
          <span className="ticket-time">{time(start)}</span>
          {s.end_time && <span className="ticket-end">– {time(new Date(s.end_time))}</span>}
          {s.format_label && <span className="chip gold">{s.format_label}</span>}
          {s.is_sold_out && !started && <span className="chip ticket-soldout">{soldOutLabel(s)}</span>}
        </div>
        {showTheatre && s.theatre && <div className="ticket-where"><TheatreLink theatre={s.theatre} /></div>}
        {s.event_label && <div className="ticket-billing">{s.event_label}</div>}

        <div className="ticket-actions">
          {started ? (
            onAttendance && <Segmented label="Did you go?" options={ATTENDED} value={s.user_attendance}
                                       onChange={v => run(() => onAttendance(s.id, v), "Couldn't save that. Try again.")} />
          ) : onRsvp && (
            <Segmented label="Your RSVP" options={RSVP} value={s.user_rsvp}
                       onChange={v => run(() => onRsvp(s.id, v), "Couldn't save your RSVP. Try again.")} />
          )}
          {!started && (
            <div className="ticket-links">
              {s.purchase_link && !s.is_sold_out && (
                <a className="btn btn-sm btn-primary" href={s.purchase_link} target="_blank" rel="noopener noreferrer">
                  Tickets ↗
                </a>
              )}
              <Menu label="Add to calendar" triggerClassName="btn btn-sm" trigger={<><CalendarIcon /> Add</>}>
                <MenuItem onSelect={googleCalendar}>Google Calendar</MenuItem>
                <MenuItem onSelect={() => { window.location.href = `${apiBase}/api/showtimes/${s.id}/ical`; }}>
                  Apple / Outlook (.ics)
                </MenuItem>
              </Menu>
            </div>
          )}
        </div>
        <ActionError>{error}</ActionError>
        {!started && rsvpNote && (
          <span className="ticket-cta">{rsvpNote.text}{rsvpNote.to && <> <Link to={rsvpNote.to}>{rsvpNote.label} →</Link></>}</span>
        )}
        {!started && <TicketDiscord showtime={s} apiBase={apiBase} groupId={groupId} />}
        {!started && s.attendance_prompt && <AttendanceAsk apiBase={apiBase} />}
        {started && s.user_attendance === "went" && (
          <div className="ticket-note">Logged to your watch history. Share your take in the discussion.</div>
        )}
      </div>
    </div>
  );
}
