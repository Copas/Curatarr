// A title's page: shown at once, with what other apps say put in after; and
// marking a film Leaving Soon turns its button into Undo, and back.
const film = `[...document.querySelectorAll("[data-titles] [data-title]")].map((e) => e.dataset.title)`;
const card = `(() => { const c = document.getElementById("actions"); return c && [...c.querySelectorAll("button")].filter((b) => b.checkVisibility()).map((b) => b.textContent.trim()).join(); })()`;
const press = (label) => `[...document.querySelectorAll("#actions button")].find((b) => b.textContent.trim() === "${label}").click()`;

export default {
  async "late parts arrive, and nothing is left waiting"({ go, js, sleep }) {
    await go("/titles?type=movie");
    const ids = await js(film);
    await go("/titles/" + ids[0]);
    let left;
    for (let i = 0; i < 40; i++) {
      left = await js(`({ busy: document.querySelectorAll("late-part[aria-busy]").length, notes: [...document.querySelectorAll(".late-note")].map((e) => e.textContent), heading: Boolean(document.getElementById("origin-heading")) })`);
      if (!left.busy) break;
      await sleep(500);
    }
    return !left.busy && !left.notes.length && left.heading ? true : left;
  },
  async "Mark as Leaving Soon becomes Undo, and back"({ go, js, sleep }) {
    await go("/titles?type=movie");
    for (const id of await js(film)) {
      await go("/titles/" + id);
      if (!((await js(card)) || "").includes("Mark as Leaving Soon")) continue;
      await js(press("Mark as Leaving Soon"));
      await sleep(4000);
      const marked = await js(card);
      if (!marked.includes("Undo") || marked.includes("Mark as")) return { marked };
      await js(press("Undo"));
      await sleep(4000);
      const back = await js(card);
      return back.includes("Mark as Leaving Soon") && !back.includes("Undo") ? true : { back };
    }
    return "no film offers it";
  },
};
