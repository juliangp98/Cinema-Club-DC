import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useShell } from "../shell/AppShell";
import PageHeader, { SectionTitle } from "../ui/PageHeader";
import Panel from "../ui/Panel";
import BigCount from "../ui/BigCount";
import Prompt from "../ui/Prompt";
import CopyButton from "../ui/CopyButton";
import ShareResult from "../ui/ShareResult";
import { RollUp, popUp } from "../ui/motion";
import ToggleChip, { RemovableChip } from "../ui/ToggleChip";
import { Segmented, ASK_ALWAYS_NEVER, POST_MODES } from "../ui/TicketRow";
import ActionError, { useAction } from "../ui/ActionError";
import { CardState } from "../ui/Loading";
import NumberInput from "../ui/NumberInput";
import Question from "../ui/Question";
import AnswerCard, { AnswerGrid, AnswerStrip, AnswerWinner, AnswerWinners } from "../ui/AnswerCard";
import SuggestInput from "../ui/SuggestInput";
import Avatar, { ClubBadge } from "../ui/Avatar";
import { PeopleLinks } from "../ui/PersonLink";
import SearchField, { SearchAction } from "../ui/SearchField";
import Select from "../ui/Select";
import { SaveStatus, SettingRow, SettingsGroup, SettingsSection, SwitchRow } from "../ui/Settings";
import { SettingsFront } from "../ui/SettingsPages";
import SectionMenu from "../ui/SectionMenu";
import StatTiles from "../ui/StatTiles";
import Facts, { MetaRow } from "../ui/Facts";
import VersusBar from "../ui/VersusBar";
import FilmCell from "../ui/FilmCell";
import LeanBar from "../ui/LeanBar";
import RouteTabs from "../ui/RouteTabs";
import MiniBingo from "../ui/MiniBingo";
import BingoGrid from "../ui/BingoGrid";
import DiaryNote from "../ui/DiaryNote";
import PaperTicket, { PaperStrip, filmTicket } from "../ui/PaperTicket";
import Poster from "../ui/Poster";
import Icon from "../ui/Icon";
import Place from "../ui/Place";
import ICON_NAMES from "../../brand/ui/names.json";
import TicketChips from "../ui/TicketChips";
import TicketRow from "../ui/TicketRow";
import ActiveFilters, { activeFilters } from "../ui/ActiveFilters";
import { askFirst } from "../ui/ask";
import Sheet, { SheetTitle } from "../ui/Sheet";
import StatStub from "../ui/StatStub";
import ChangeList from "../ui/ChangeList";
import TheatrePicker from "../ui/TheatrePicker";
import TheatreMap, { MixBar, VIEWS } from "../ui/TheatreMap";
import CityMenu from "../shell/CityMenu";
import { keep } from "../storage";
import "./StyleguidePage.css";

// The style guide (R15), for club admins: every piece of the UI kit in one
// place, live, so new features pick from here instead of inventing their own.
// Nothing on it saves anything. Linked from Club → Settings.
const BADGES = [["", "Closed"], ["go", "Going"], ["gold", "Maybe"], ["strong", "Saw it"], ["discord", "via Discord"],
                ["solid", "3 tonight"]];
const SAMPLE_GAMES = [{ value: "random", label: "Random" }, { value: "trivia", label: "Trivia" },
                      { value: "who_said", label: "Who said it" }];
const SAMPLE_CHANGES = [
  { id: 1, text: "Kernels: +5 for running the raffle", by: "Ana", at: "2026-12-20T18:00:00Z", can_undo: true },
  { id: 2, text: "Name here: Nana", by: "Ana", at: "2026-12-18T18:00:00Z", undone: "Undone by Bo", can_undo: false },
];
const SAMPLE_SHOW = { id: 0, start_time: "2099-11-09T21:45:00", end_time: "2099-11-10T00:02:00", purchase_link: null,
                      theatre: { slug: "afi", name: "AFI Silver Theatre" }, format_label: "35mm" };
const SAMPLE_CITIES = [
  { slug: "dc", name: "Washington, DC", short: "DC", areas: [{ key: "dc", label: "DC" }, { key: "maryland", label: "Maryland" }] },
  { slug: "testville", name: "Testville", short: "TV", areas: [{ key: "downtown", label: "Downtown" }] },
];
const SAMPLE_THEATRES = [
  { slug: "suns", name: "Suns Cinema", short_name: "SUNS", color: "#e8a838", city: "dc", area_label: "DC" },
  { slug: "afi", name: "AFI Silver Theatre", short_name: "AFI", color: "#c45c3a", city: "dc", area_label: "Maryland" },
  { slug: "tv-house", name: "Testville House", short_name: "TV HOUSE", color: "#6aa08f", city: "testville", area_label: "Downtown" },
];
const SAMPLE_VISITS = { 1: { id: 1, name: "Ana", avatar_color: "#5fa392" }, 2: { id: 2, name: "Ben", avatar_color: "#8fb3e8" } };
const SAMPLE_MAP = { city: "dc", size: [1760, 1428], people: SAMPLE_VISITS, theatres: [
  { slug: "suns", name: "Suns Cinema", label: "Suns", x: 830, y: 480, side: "left", visits: 9, key: 1, films: 31, tonight: 2, r: { who: 72, plays: 70, tonight: 52 }, mix: [{ kind: "repertory", share: 78 }, { kind: "independent", share: 22 }] },
  { slug: "afi", name: "AFI Silver Theatre", label: "AFI Silver", x: 1000, y: 200, side: "right", visits: 6, key: 2, films: 44, tonight: 3, r: { who: 62, plays: 84, tonight: 60 }, mix: [{ kind: "independent", share: 60 }, { kind: "documentary", share: 40 }] },
  { slug: "tv-house", name: "Testville House", label: "Testville", x: 700, y: 900, side: "under", visits: 2, key: null, films: 12, tonight: 0, r: { who: 38, plays: 46, tonight: 16 }, mix: [{ kind: "big", share: 100 }] },
  { slug: "far", name: "The Far One", label: "The Far One", x: 0, y: 700, off: "left", visits: 1, key: null, films: 3, tonight: 0, r: { who: 30, plays: 30, tonight: 16 }, mix: [] },
] };

const TMDB = "https://image.tmdb.org/t/p/w342";
const ANSWERS = [
  { id: 1, text: "Agnès Varda", extra: { kind: "person", detail: "Cléo from 5 to 7", photo_url: `${TMDB}/aXnFLmz9EaRCt93uEXns8WVPmSG.jpg` } },
  { id: 2, text: "The Thing", extra: { kind: "film", year: 1982, poster_url: `${TMDB}/tzGY49kseSE9QAKk47uuDGwnSCu.jpg` } },
  { id: 3, text: "In the Mood for Love", extra: { kind: "film", detail: "Wong Kar-wai", poster_url: `${TMDB}/8BgGbbWiLNhPtkMkN0gGTnbtvBv.jpg` } },
  { id: 4, text: "Suspiria", extra: { kind: "film", year: 1977, poster_url: `${TMDB}/f4EJQrq5bKCqJK6I5moST9kur2p.jpg` } },
  { id: 5, text: "A film with no poster", extra: { kind: "film", detail: "Shows its name instead" } },
];

const SAMPLE_SQUARES = ["On film", "Not in English", "Before 1970", "Late show", "Free", "A museum", "A director's debut", "With a friend", "At home"]
  .map((label, i) => {
    const film = { 0: ANSWERS[1], 1: ANSWERS[2], 8: ANSWERS[4] }[i];
    const by = film && { title: film.text, poster_url: film.extra.poster_url, start_time: "2099-01-12T21:30:00", theatre: "Suns Cinema" };
    return { key: i === 4 ? "free" : `s${i}`, label, hint: "What fills it", done: !!film || i === 4, line: [0, 4, 8].includes(i),
             ...(i === 8 ? { home: { ...by, watched_on: "2099-01-14" } } : { by }) };
  });

const FOUR = { options: ["The Thing", "In the Mood for Love", "Suspiria", "Hairspray"],
               beside: [...ANSWERS.slice(1, 4).map(a => a.extra.poster_url), `${TMDB}/n78VVWG1jsEpMCtcye13wy1RiAx.jpg`] };
// Each with what it's told once it's answered.
const QUESTIONS = [
  [{ prompt: "Which of these did Wong Kar-wai direct?", ...FOUR }, () => ({ answer: 1 })],
  [{ prompt: "Put these in order, oldest first.", shape: "order", ...FOUR },
   yours => ({ answer: 13, yours, order: [2, 0, 3, 1], notes: ["1982", "2000", "1977", "1988"] })],
  [{ prompt: "The Thing: two of these are true. Which is the lie?", options: ["Kurt Russell is in it", "It came out in 1982", "It runs 2h 40m"],
     above: [{ url: FOUR.beside[0], alt: "The poster of The Thing" }] }, () => ({ answer: 2, notes: [null, null, "The lie. It runs 1h 49m."] })],
];

const SAMPLE_SET = { path: "/styleguide?tab=settings", pages: [{ key: "a", label: "A page of settings", icon: "edit" }, { key: "b", label: "Theatres", icon: "theatre" }] };

function SampleQuestion({ q, told }) {
  const [mine, setMine] = useState(null);
  return <Question q={mine === null ? q : { ...q, ...told(mine) }} picked={mine} onAnswer={setMine} />;
}

const RESULTS = [
  { title: "Marquee, Dec 26", marks: "💡💡💡💡🌑🌑", said: "Solved it with 5 letters and 4 of 6 bulbs lit", path: "/play/puzzles" },
  { title: "Repertory bingo, December", marks: "🎟️🎟️🎟️\n🌑⭐🌑\n🌑🎟️🌑", said: "Bingo, with 4 of 8 squares", path: "/play/bingo" },
];

export default function StyleguidePage() {
  const shell = useShell();
  const [seg, setSeg] = useState("ask");
  const [mode, setMode] = useState("never");
  const [on, setOn] = useState(true);
  const [picked, setPicked] = useState(["Agnès Varda", "Wong Kar-wai"]);
  const [find, setFind] = useState("");
  const [sw, setSw] = useState(true);
  const [sw2, setSw2] = useState(false);
  const [tickets, setTickets] = useState(null);
  const [rsvp, setRsvp] = useState(null);
  const [sheet, setSheet] = useState(false);
  const [filters, setFilters] = useState(() => activeFilters({ rarity: "rare", shelf: "classics", tod: "late" }, ["rarity", "shelf", "tod"], { multi: new Set() }));
  const [pick, setPick] = useState("random");
  const [role, setRole] = useState("member");
  const [picks, setPicks] = useState(["afi"]);
  const [num, setNum] = useState(5);
  const [answer, setAnswer] = useState(1);
  const [typed, setTyped] = useState("");
  const [mapView, setMapView] = useState("who");
  const [spot, setSpot] = useState("suns");
  const [take, setTake] = useState(1);
  const [error, run] = useAction();
  if (!shell?.group) return null;
  if (shell.role !== "admin") return <Navigate to="/club" replace />;
  const me = { name: "Your Name", id: 1 };

  return (
    <div className="page styleguide">
      <PageHeader title="Style guide" back={{ to: "/club?tab=settings", label: "Club settings" }}
                  meta={[{ label: "UI kit", gold: true }, { label: "Admins only" }, { label: "Nothing here saves" }]} />
      <p className="ui-note">The pieces every page is built from. Reach for these before writing new CSS.</p>

      <SectionTitle link={{ to: "/club?tab=settings", label: "A section link →" }}>Headings</SectionTitle>
      <p className="ui-hint">PageHeader (title, back link, meta chips) and SectionTitle (with an optional link at its end).
        A <span className="ui-group-label styleguide-inline">.ui-group-label</span> heads a small group inside a section
        (an area, a city).</p>

      <SectionTitle>Page width</SectionTitle>
      <p className="ui-hint">Every page is one width: <code>.page</code> uses <code>--page-max</code> (index.css) and nothing else
        sets a page width. A page that needs columns splits that width (.ui-split) instead.</p>

      <SectionTitle>Buttons</SectionTitle>
      <div className="styleguide-row">
        <button type="button" className="btn btn-primary">Primary</button>
        <button type="button" className="btn">Default</button>
        <button type="button" className="btn btn-ghost">Ghost</button>
        <button type="button" className="btn btn-danger">Danger</button>
        <button type="button" className="btn btn-discord">Discord</button>
        <button type="button" className="btn" disabled>Disabled</button>
      </div>
      <div className="styleguide-row">
        <button type="button" className="btn btn-sm btn-primary">Small</button>
        <button type="button" className="btn btn-sm">Small</button>
        <button type="button" className="btn btn-lg">Large</button>
        <button type="button" className="linkish">A link-style button</button>
        <CopyButton text="https://cinemaclubdc.com" label="Copy link" what="this link" className="btn btn-sm" />
      </div>

      <SectionTitle>Results to share</SectionTitle>
      <p className="ui-hint">Under every result: &lt;ShareResult send={"{…}"} /&gt;. The words and the emoji come with the result from the server (backend/share_lines.py), so the
        bot&apos;s say the same. Never an answer, and nobody else&apos;s name. On a phone Share opens its own way of sending; elsewhere it copies.</p>
      <div className="ui-grid-list cols">
        {RESULTS.map(s => <ShareResult key={s.title} send={s} />)}
      </div>

      <SectionTitle>Icons</SectionTitle>
      <p className="ui-hint">Our own, in place of emoji: &lt;Icon name="stub" /&gt;, drawn in frontend/brand/ui as if cut from the ticket in the
        site's mark. An icon earns its place by standing in for words (a count, a tick, a lock), by marking which game something is where
        several are mixed, or as navigation. Never beside a word that already says it, and one to a card, at the top. The standard popcorn emoji
        stays, after a number of kernels (5 🍿) and nowhere else. Alone, an icon needs a label.</p>
      <ul className="styleguide-icons" aria-label="Every icon">
        {Object.entries(ICON_NAMES).filter(([, n]) => n.site).map(([name, { means }]) => (
          <li key={name}><Icon name={name} /><span><b>{name}</b><small>{means}</small></span></li>
        ))}
      </ul>
      <div className="styleguide-row" aria-label="Icon sizes">
        {[14, 16, 20, 24, 32].map(size => <Icon key={size} name="stub" size={size} label={`${size} pixels`} />)}
        <span className="ui-hint">14 is for check, cross, lock, clock and stub only. 16 beside words, 20 in rows, 24 on tiles.</span>
      </div>

      <SectionTitle>Chips and badges</SectionTitle>
      <div className="styleguide-row">
        <span className="chip">Chip</span>
        <span className="chip gold">Gold chip</span>
        <ToggleChip on={on} onClick={() => setOn(v => !v)} count={12}>Toggle chip</ToggleChip>
        {picked.map(p => <RemovableChip key={p} label={p} onRemove={() => setPicked(xs => xs.filter(x => x !== p))}>{p}</RemovableChip>)}
      </div>
      <div className="styleguide-row">
        {BADGES.map(([tone, label]) => <span key={label} className={`ui-badge ${tone}`}>{label}</span>)}
      </div>
      <p className="ui-hint">Chips are things you can pick or that describe; badges (.ui-badge) are small status labels.</p>

      <SectionTitle>Choices</SectionTitle>
      <div className="styleguide-row">
        <Segmented label="Ask / Always / Never" options={ASK_ALWAYS_NEVER} value={seg} onChange={v => setSeg(v || "ask")} />
        <Segmented label="Club posts" options={POST_MODES} value={mode} onChange={v => setMode(v || "never")} />
      </div>
      <div className="share-sheet-body styleguide-stretch">
        <Segmented label="Stretched (sample)" options={POST_MODES} value={mode} onChange={v => setMode(v || "never")} />
      </div>
      <p className="ui-hint">As wide as its words in a row; in a sheet's column (or any parent that stretches it) the buttons share the width.</p>
      <div className="share-sheet-body styleguide-stretch">
        <Select label="Dropdown (sample)" value={pick} onChange={setPick} options={SAMPLE_GAMES} />
      </div>
      <div className="styleguide-row">
        <Select size="sm" label="Small dropdown (sample)" value={role} onChange={setRole}
                options={[{ value: "member", label: "Member" }, { value: "organizer", label: "Organizer" }]} />
        <ToggleChip on>Chip beside it</ToggleChip>
      </div>
      <p className="ui-hint">Dropdowns (ui/Select): the field look with the chevron inside; size "sm" is chip-sized for rows and filter bars.</p>
      <div className="styleguide-row">
        <label htmlFor="sg-number">Questions, 3 to 10</label>
        <NumberInput id="sg-number" value={num} min={3} max={10} onChange={setNum} />
      </div>
      <p className="ui-hint">NumberInput: a whole number, held to its limits when you leave the box, so it can be cleared and retyped.</p>

      <SectionTitle>Search</SectionTitle>
      <p className="ui-hint">One search bar everywhere (ui/SearchField): Discover, Browse, the Calendar, Help, Your taste, Find a club. Enter searches; a button at the end ("Ask") is optional.</p>
      <SearchField label="Search (sample)" placeholder="Search, or describe what you want" value={find} onChange={setFind}
                   action={<SearchAction aria-label="Ask the AI (sample)" disabled={find.trim().length < 3}>Ask</SearchAction>} />

      <SectionTitle>Poll answers</SectionTitle>
      <p className="ui-hint">An answer with a poster or a photo is a card; the rest of a poll's answers are plain rows. Type three letters for films and people.</p>
      <AnswerGrid label="Sample answers">
        {ANSWERS.map(a => <AnswerCard key={a.id} option={a} on={answer === a.id} badge={<Icon name="check" size={16} />} onClick={() => setAnswer(a.id)} />)}
      </AnswerGrid>
      <AnswerStrip options={ANSWERS} />
      <AnswerWinner option={ANSWERS[0]}>You got it (+4 🍿).</AnswerWinner>
      <AnswerWinners label="Sample winners" winners={[["Best Director", 0], ["Best Horror", 1], ["Best Picture", 2]].map(([question, i]) => ({ ...ANSWERS[i], question }))} />
      <SuggestInput value={typed} onChange={setTyped} onPick={r => setTyped(r.text)} label="Sample answer" placeholder="An answer: a film, a person or anything"
                    search={async q => ANSWERS.filter(a => a.text.toLowerCase().includes(q.toLowerCase())).map(a => ({ ...a, sub: a.extra.detail }))} />

      <SectionTitle>Trivia questions</SectionTitle>
      <p className="ui-hint">Question: whatever its shape, on the trivia card, in a challenge and for whoever checks today's. It fits the room it's given: four posters are a row, or
        two by two; three choices stack on a phone. Tap films to put them in order, tap again to take one back. Yours and the right one are marked.</p>
      {QUESTIONS.map(([q, told]) => <SampleQuestion key={q.prompt} q={q} told={told} />)}

      <SectionTitle>Theatres and cities</SectionTitle>
      <p className="ui-hint">TheatrePicker is the one way to choose theatres (a club's, starting a club, Your taste, the Where
        filter): your city's by area, then "Other cities" with a heading per city. With more than one city, the top bar has a
        city menu (shell/CityMenu, only without a club) and a theatre outside yours carries its city (CityTag).</p>
      <TheatrePicker theatres={SAMPLE_THEATRES} home="dc" cities={SAMPLE_CITIES} label="Sample theatres"
                     isOn={slug => picks.includes(slug)} count={slug => (slug === "afi" ? 12 : undefined)}
                     onToggle={slug => setPicks(xs => (xs.includes(slug) ? xs.filter(x => x !== slug) : [...xs, slug]))} />
      <div className="styleguide-row">
        <CityMenu cities={SAMPLE_CITIES} city="dc" onPick={() => {}} />
        <span>Testville House<span className="ui-badge city-tag">TV</span></span>
      </div>

      <SectionTitle>Settings</SectionTitle>
      <p className="ui-hint">Every setting on the site (ui/Settings): small group headings, rows with the label and a plain sentence on the
        left and the control on the right (a switch for on / off, which stays beside its words on phones; a segmented choice for three
        ways, under them). They save as they change, and say so beside the one you changed (SavedBeside). The club's settings and yours are a
        front with a row for each page, saying what it's set to now, and the pages (ui/SettingsPages). A long page of sections, like Help, has a
        section menu (ui/SectionMenu) beside it.</p>
      <div className="styleguide-stack" aria-label="Sample front"><SettingsFront set={SAMPLE_SET} items={SAMPLE_SET.pages.map((page, i) => ({ page, now: ["What it's set to now", "9 followed"][i] }))} /></div>
      <div className="ui-split side-top" style={{ "--split-side": "200px" }}>
        <div className="styleguide-stack">
          <SaveStatus status={{ ok: true, text: "Saved" }} />
          <SettingsSection id="sg-settings" title="A section" intro="One line on what these settings cover.">
            <SettingsGroup title="A group">
              <SwitchRow label="An on / off setting" hint="What it does, in a few words." checked={sw} onChange={setSw} />
              <SwitchRow label="Another, off" hint="Off until someone turns it on." checked={sw2} onChange={setSw2} />
              <SettingRow label="A three-way choice" hint="Ask, Always or Never.">
                <Segmented label="Three-way (sample)" options={ASK_ALWAYS_NEVER} value={seg} onChange={v => setSeg(v || "ask")} />
              </SettingRow>
            </SettingsGroup>
          </SettingsSection>
          <p className="ui-hint">ChangeList: what changed and who by, with Undo while it can still be undone.</p>
          <ChangeList onUndo={() => {}} items={SAMPLE_CHANGES} />
        </div>
        <div className="ui-split-side"><SectionMenu label="Sample sections" items={[{ id: "sg-settings", label: "A section" }, { id: "sg-other", label: "Another" }]} /></div>
      </div>

      <SectionTitle>Panels</SectionTitle>
      <p className="ui-hint">Every box sits on the one card surface (--card-bg, --card-border, --card-radius, --card-pad).</p>
      <div className="styleguide-grid">
        <Panel title="Panel" hint="A hint beside the title">The default box.</Panel>
        <Panel tone="gold" title="Gold" hint="Games">For games and highlights.</Panel>
        <Panel tone="go" title="Go" hint="Green edge">"Did you make it?" and other yes-moments.</Panel>
        <Panel tone="tile" title="Tile" kicker>Compact, for side rails.</Panel>
        <Panel title="With a list"><ul className="ui-bullets"><li>One thing to know.</li><li>And another.</li></ul></Panel>
        <Panel tone="plain" title="Plain" kicker>No box: something to read. A box is for what you can act on.</Panel>
      </div>
      <Panel tone="callout" title="Callout" actions={<button type="button" className="btn btn-primary">Do the thing</button>}>
        <p>A big title with its action beside it: the one thing a page wants you to do next.</p>
      </Panel>
      <Prompt question="A question asked in place?" hint="Prompt: a hint, anything to pick, buttons beside it, × to put it away."
              onClose={() => {}}
              actions={<>
                <button type="button" className="btn btn-sm btn-primary">Yes</button>
                <button type="button" className="btn btn-sm">Not now</button>
              </>} />

      <SectionTitle>Loading and errors</SectionTitle>
      <p className="ui-hint">CardState: one card or list still loading, or that couldn't load. A whole page uses Loading and LoadError.
        useAction with ActionError: something you did that didn't work, said beside the button. Nothing fails without saying so.</p>
      <div className="styleguide-grid">
        <Panel title="Still loading"><CardState what="this card" /></Panel>
        <Panel title="Couldn't load"><CardState what="this card" error onRetry={() => {}} /></Panel>
        <Panel title="Didn't save">
          <button type="button" className="btn btn-sm" onClick={() => run(async () => { throw new Error("sample"); }, "Couldn't save that. Try again.")}>Try to save</button>
          <ActionError>{error}</ActionError>
        </Panel>
      </div>

      <SectionTitle>Tabs</SectionTitle>
      <p className="ui-hint">RouteTabs: tabs that are pages, each with its own address (Play's Today, Challenges, Trivia…).
        Segmented is for a choice inside one page. `count` says how many wait on a tab, and `pin` keeps one at the row's end.</p>
      <RouteTabs label="Sample tabs" tabs={[{ to: "/styleguide", label: "Style guide", end: true }, { to: "/play", label: "Play" },
                                            { to: "/play/records", label: "Records" }]} />
      <RouteTabs label="More sample tabs" tabs={[{ to: "/styleguide", label: "Members", on: true, count: 1, counted: "1 asking to join" }]}
                 pin={{ to: "/club?tab=settings", label: "Settings", icon: "filter" }} />

      <SectionTitle>Numbers and tables</SectionTitle>
      <p className="ui-hint">Numbers people can scan, never a run-on line joined with dots. StatTiles for numbers at a glance
        (game records, club totals; size="sm" inside a card); Facts for a few label/value chips (a record, a poll score);
        MetaRow for a card's details, in words with no icons, the one that matters most in gold; VersusBar to set two numbers
        side by side; LeanBar for how many are under, about the same and over; FilmCell for a film in a table (.film-table). .ui-table (in .ui-table-wrap, which scrolls on phones) for rows to compare, with a sort button in
        each heading.</p>
      <StatTiles label="Sample records" items={[{ label: "Trivia", value: "72%", sub: "18 of 25, best streak 6" },
                                                 { label: "Bingo", value: "2 lines", sub: "1 full card" },
                                                 { label: "Polls", value: 4, sub: "right picks" }]} />
      <StatTiles size="sm" label="Sample small tiles" items={[{ label: "Won", value: "3–1" }, { label: "Pot", value: "20 🍿" },
                                                               { label: "Players", value: 4 }]} />
      <Facts label="Sample facts" items={[{ label: "Record", value: "3–1" }, { label: "Won", value: "75%", tone: "good" },
                                          { label: "You vs them", value: "0–2", tone: "bad" }, { label: "Place", value: "1st", tone: "gold" }]} />
      <MetaRow label="Sample details" items={[{ text: "Bo started it" }, { text: "3 games" }, { text: "5 🍿 each, pot 10 🍿" },
                                              { text: "closes in 2 days", strong: true }]} />
      <VersusBar label="Sample comparison: Bo 120 kernels, you 80" rows={[{ label: "Bo", value: 120 }, { label: "You", value: 80, tone: "you" }]} />
      <LeanBar lower={14} same={2} higher={4} label="Sample lean: lower on 14 of 20, higher on 4, about the same on 2" />
      <div className="styleguide-row">
        {[1, 2, 3, 4].map(n => <Place key={n} n={n} />)}
        <span className="ui-hint">Place: where someone finished or stands, gold for the first three. A number, never a medal.</span>
      </div>
      <div className="ui-table-wrap">
        <table className="ui-table" aria-label="Sample table">
          <thead><tr><th scope="col">Member</th><th scope="col" aria-sort="descending"><button type="button">Trivia ↓</button></th>
            <th scope="col"><button type="button">Polls</button></th></tr></thead>
          <tbody><tr className="me"><td>You</td><td>72%</td><td>4</td></tr><tr><td>A member</td><td>60%</td><td>6</td></tr></tbody>
        </table>
      </div>

      <table className="ui-table film-table" aria-label="Sample films">
        <thead><tr><th scope="col" className="film-cell">Film</th><th scope="col">Club</th></tr></thead>
        <tbody><tr><td className="film-cell"><FilmCell film={{ title: "Suspiria", year: 1977, poster_url: ANSWERS[3].extra.poster_url }} /></td><td>4.3</td></tr></tbody>
      </table>

      <SectionTitle>Tickets</SectionTitle>
      <p className="ui-hint">TicketChips filter by ticket status (kept in the address); TicketRow is one showing: time, theatre,
        RSVP, tickets, add to calendar. Sold out, or off sale (gone from the theatre's site, likely sold out), still takes RSVPs.</p>
      <TicketChips value={tickets} onChange={setTickets} />
      <TicketRow showtime={{ ...SAMPLE_SHOW, is_sold_out: true, off_sale: true, user_rsvp: rsvp }} apiBase="" onRsvp={(_, v) => setRsvp(v)} />

      <SectionTitle>Paper, and what a color means</SectionTitle>
      <p className="ui-hint">A theatre's color says where; a poster's color says which film. PaperTicket is a showing someone has
        plans for or went to, on paper in its theatre's color with the film's poster; PaperStrip is its where and when inside a dark card. A theatre we
        don't list, or home, is plain cream (filmTicket makes one from a film, with just its day). DiaryNote is what someone wrote
        about it on Letterboxd: stars, ♥ liked, ↻ seen before, and the start of the review. A poster's color goes behind its film's title and behind a poll's winner, and on nothing you tap.</p>
      <ul className="ticket-list">
        <PaperTicket as="li" title="In the Mood for Love" poster={ANSWERS[2].extra.poster_url} at="2099-01-09T19:00:00" theatre={SAMPLE_THEATRES[1]} format="35mm" chip="Going"
                     onOpen={() => {}} />
        <PaperTicket as="li" title="Suspiria" at="2099-01-12T21:30:00" theatre={SAMPLE_THEATRES[0]} poster={ANSWERS[3].extra.poster_url}
                     onOpen={() => {}}><DiaryNote log={{ rating: 4 }} className="paper-note" /></PaperTicket>
        <PaperTicket as="li" title="Hairspray" poster={`${TMDB}/n78VVWG1jsEpMCtcye13wy1RiAx.jpg`} at="2099-01-14T18:45:00" theatre={{ name: "Senator Theatre, Baltimore" }}
                     actions={<><button type="button" className="btn btn-sm selected">Went</button><button type="button" className="btn btn-sm">Didn't go</button></>} />
        <PaperTicket as="li" {...filmTicket({ title: "Paddington", year: 2014, poster_url: `${TMDB}/wpchRGhRhvhtU083PfX2yixXtiw.jpg`, seen_on: "2099-01-15", place: "home" })}
                     actions={<button type="button" className="btn btn-sm">Fix</button>}>
          <DiaryNote log={{ rating: 4.5, liked: true, rewatch: true, review: "A very kind bear." }} className="paper-note" />
        </PaperTicket>
      </ul>
      <p className="ui-hint">BigCount opens a page about one number: the number in the marquee face, what it counts, and two or three smaller ones at the far end.</p>
      <BigCount value={41} label="films in 2099" side={["4 in January", "10 at Suns", "13 at home"]} action={<button type="button" className="btn btn-primary">Add a stub</button>} />
      <p className="ui-hint">StatStub is one true thing about what someone's been watching, a few at most and none when there's nothing worth saying: its number on
        the stub, the film's poster or an icon, and a sentence that makes sense by itself. A button to send it goes at the end.</p>
      <ul className="ticket-list stat-stubs">
        <StatStub stat={{ text: "Your longest sit this year: Suspiria, 2h 32m.", number: "152", unit: "minutes", picture: { poster: ANSWERS[3].extra.poster_url }, film: { title: "Suspiria" } }}
                  action={<button type="button" className="btn btn-sm">Share</button>} />
        <StatStub stat={{ text: "Ana went to the movies five weeks in a row, up to December 13.", number: "5", unit: "weeks", picture: { icon: "calendar" }, film: null }} />
      </ul>
      <Panel title="Inside a card"><PaperStrip at="2099-01-09T19:00:00" theatre={{ ...SAMPLE_THEATRES[0], name: "Suns" }} format="35mm" /></Panel>
      <AnswerWinner option={{ ...ANSWERS[1], color: "#1c4b5f" }}>On its poster's color.</AnswerWinner>

      <SectionTitle>The mark, and films with no poster</SectionTitle>
      <p className="ui-hint">The District as a torn ticket. Every size comes from <code>brand/icons.mjs</code>: small ones drop the
        stars and dots. A film with no poster shows its title over the mark, or its initials when there's no room.</p>
      <div className="styleguide-row styleguide-marks">
        <img src="/icon-192.png" alt="The app icon" width="96" height="96" />
        <img src="/icon.svg" alt="The tab icon" width="32" height="32" />
        <Poster movie={{ title: "The Umbrellas of Cherbourg" }} className="styleguide-ph" />
        <Poster movie={{ title: "The Umbrellas of Cherbourg" }} className="styleguide-ph small" />
      </div>

      <SectionTitle>The map of theatres</SectionTitle>
      <p className="ui-hint">TheatreMap has three views (VIEWS): who goes, in the color of whoever holds the keys; what plays, by kind; and
        tonight. Outlines are in <code>maps.json</code>. Without <code>onPick</code> it's a strip, for a link to it. MixBar is one theatre's kinds.</p>
      <div className="styleguide-row"><Segmented label="Sample map view" options={VIEWS} value={mapView} onChange={v => v && setMapView(v)} /></div>
      <div className="styleguide-map"><TheatreMap map={SAMPLE_MAP} view={mapView} selected={spot} onPick={setSpot} /></div>
      <div className="styleguide-map strip"><TheatreMap map={SAMPLE_MAP} /></div>
      <MixBar mix={SAMPLE_MAP.theatres[0].mix} />

      <SectionTitle>Motion</SectionTitle>
      <p className="ui-hint">Something moves when it has just happened, once, and not far. Three timings (index.css): <code>--quick</code> (0.15s)
        answers a tap, <code>--move</code> (0.24s) brings something in, <code>--slow</code> (0.45s) is a moment. <code>--ease</code> settles, <code>--spring</code> has
        a little give. Pages, reading and scrolling don't move, only a spinner loops, and someone who asks for less motion gets none.</p>
      <ul className="styleguide-motion">
        <li><strong>A number rolls up</strong> when it arrives or changes: kernels, scores, films (RollUp).</li>
        <li><strong>A ticket drops in and its stub tears off</strong> when a film's just been added (PaperTicket <code>fresh</code>).</li>
        <li><strong>Keys turn over</strong> the first time you see a takeover (TheatreMap, from <code>map.taken</code>).</li>
        <li><strong>A winner drops in</strong> when it's called while you're looking (AnswerWinner <code>fresh</code>).</li>
        <li><strong>A small pop-up</strong> says a result or a milestone you'd otherwise miss (popUp). It's on the page too.</li>
        <li><strong>Lists arrive once</strong>, menus roll down, sheets slide, right and wrong pop. The kit does these by itself.</li>
      </ul>
      <div className="styleguide-row">
        <button type="button" className="btn" onClick={() => { keep("map-taken", null); setTake(n => n + 1); }}>Play them again</button>
        <button type="button" className="btn" onClick={() => popUp("Paddington is on your list.")}>Show a pop-up</button>
      </div>
      <div className="styleguide-moments" key={take}>
        <BigCount value={40 + take} label="films in 2099" />
        <PaperTicket title="Suspiria" at="2099-01-12T21:30:00" theatre={SAMPLE_THEATRES[0]} poster={ANSWERS[3].extra.poster_url} fresh />
        <AnswerWinner option={{ ...ANSWERS[1], color: "#1c4b5f" }} fresh />
        <div className="styleguide-map strip"><TheatreMap map={{ ...SAMPLE_MAP, taken: { theatre: "suns", from: 2, by: 1 } }} /></div>
      </div>

      <SectionTitle>Bingo</SectionTitle>
      <p className="ui-hint">MiniBingo is a card at a glance (a line gives a gold edge, a full card a double one); BingoGrid is the
        card itself, square by square, with the poster of the film that filled each (compact for someone else's). A filled square has a
        dashed edge, and one on a finished line a solid edge and a soft tint. The picture of a card in Discord is drawn the same.</p>
      <div className="styleguide-row">
        <MiniBingo cells={[1, 0, 0, 0, 1, 0, 0, 0, 1].map(Boolean)} line size="md" label="A line" />
        <MiniBingo cells={Array(9).fill(true)} full size="md" label="A full card" />
        <MiniBingo cells={[1, 1, 0, 0, 1, 0, 0, 0, 0].map(Boolean)} label="Three of nine" />
      </div>
      <BingoGrid squares={SAMPLE_SQUARES} label="Sample card" compact />

      <SectionTitle>Sheets</SectionTitle>
      <p className="ui-hint">Sheet: a panel over the page for details (a showing, a member's card). × or Escape closes it.</p>
      <button type="button" className="btn" onClick={() => setSheet(true)}>Open a sheet</button>
      {sheet && (
        <Sheet label="Sample sheet" onClose={() => setSheet(false)}>
          <div className="share-sheet-body">
            <SheetTitle>A sheet</SheetTitle>
            <p className="ui-hint">Its title, then what it's about.</p>
          </div>
        </Sheet>
      )}

      <p className="ui-hint">askFirst: a question before something you can't take back, never the browser's pop-up. It names
        what happens, and its buttons say what they do.</p>
      <button type="button" className="btn" onClick={() => askFirst("Delete this poll?", { yes: "Delete poll", danger: true,
        detail: "Its votes go too, and this can't be undone." })}>Ask first</button>

      <SectionTitle>Filters that are on</SectionTitle>
      <p className="ui-hint">ActiveFilters: each one takes itself off (Browse, the Calendar on phones).</p>
      <ActiveFilters items={filters} onRemove={f => setFilters(fs => fs.filter(x => x !== f))} onClear={() => setFilters([])} />

      <SectionTitle>Text</SectionTitle>
      <p className="ui-note">.ui-note — a muted lead-in under a heading.</p>
      <p className="ui-hint">.ui-hint — small muted help beside or under a control.</p>

      <SectionTitle>People and clubs</SectionTitle>
      <div className="styleguide-row">
        <Avatar user={me} size={24} /><Avatar user={me} size={32} /><Avatar user={me} size={48} />
        <span className="faces">{Object.values(SAMPLE_VISITS).map(u => <Avatar key={u.id} user={u} size={32} />)}</span>
        <ClubBadge group={shell.group} size={24} /><ClubBadge group={shell.group} size={48} />
      </div>
      <p className="ui-hint">PeopleLinks: <PeopleLinks users={Object.values(SAMPLE_VISITS)} />, or <PeopleLinks users={["Ana", "Ben", "Cam", "Dee", "Morgan"].map((name, i) => ({ id: i + 1, name }))} /></p>
    </div>
  );
}
