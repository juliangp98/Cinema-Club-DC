import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { askFirst } from "../src/ui/ask";
import { answerAsk, renderPage } from "./support";

// "Are you sure?" in the site's own dialog (ui/ask.jsx).

function Asker({ said }) {
  return <button type="button" onClick={async () => said(await askFirst("Delete this poll?", { detail: "Its votes go too.", yes: "Delete poll", danger: true }))}>Delete</button>;
}

test("yes, no, Escape and × each answer, and the focus goes back", async () => {
  const said = vi.fn();
  renderPage(<Asker said={said} />);
  const open = screen.getByRole("button", { name: "Delete" });
  await userEvent.click(open);
  expect(screen.getByRole("dialog", { name: "Delete this poll?" })).toHaveTextContent("Its votes go too.");
  expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();            // Enter doesn't delete anything
  await answerAsk("Delete this poll?", "Delete poll");
  await waitFor(() => expect(said).toHaveBeenLastCalledWith(true));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(open).toHaveFocus();
  await userEvent.click(open);
  await answerAsk("Delete this poll?", "Cancel");
  await waitFor(() => expect(said).toHaveBeenCalledTimes(2));
  await userEvent.click(open);
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(said).toHaveBeenCalledTimes(3));
  await userEvent.click(open);
  await answerAsk("Delete this poll?", "Close");
  await waitFor(() => expect(said).toHaveBeenCalledTimes(4));
  expect(said.mock.calls.slice(1)).toEqual([[false], [false], [false]]);
});

test("the browser's own pop-up isn't used anywhere", () => {
  const files = import.meta.glob("../src/**/*.{js,jsx}", { query: "?raw", import: "default", eager: true });
  expect(Object.entries(files).filter(([, text]) => /window\.confirm|window\.alert/.test(text)).map(([f]) => f)).toEqual([]);
});
