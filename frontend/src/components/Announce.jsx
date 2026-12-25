import { useState } from "react";
import { useShell } from "../shell/AppShell";
import { Segmented } from "../ui/TicketRow";

// "Post it in the channel": the creator's call on the spot, for a challenge, a tournament or Closest the club can see, in a
// club on Discord.
export function useAnnounce() {
  const shell = useShell();
  const canAnnounce = !!(shell?.group?.discord && shell?.user?.discord_clubs?.includes(shell.group.id));
  const [post, setPost] = useState(() => (shell?.user?.share_prefs?.challenge === "never" ? "none" : "now"));
  return { canAnnounce, post, setPost };
}

// `note`: what to know if it isn't posted.
export function AnnounceChoice({ announce, note = "Then tell the people you invite yourself: it waits on their Play page." }) {
  return announce.canAnnounce && (
    <>
      <span className="share-label">Discord</span>
      <Segmented label="Discord" options={[{ status: "now", label: "Post it in the channel" }, { status: "none", label: "Don't post" }]}
                 value={announce.post} onChange={v => v && announce.setPost(v)} />
      {announce.post === "none" && <p className="ui-hint">{note}</p>}
    </>
  );
}
