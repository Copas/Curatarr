// Settings: the list narrows as you type, says so when nothing matches, and a
// setting's link lands on it, opened.
const state = `({
  shown: [...document.querySelectorAll("#settings-pages li")].filter((e) => e.offsetParent).map((e) => e.textContent.trim()),
  none: !document.getElementById("settings-none").hidden,
  found: document.getElementById("settings-found").textContent,
})`;
const type = (text) => `(() => { const box = document.getElementById("settings-q"); box.value = ${JSON.stringify(text)}; box.dispatchEvent(new Event("input", { bubbles: true })); })()`;

export default {
  async "typing narrows the list"({ go, js }) {
    await go("/settings/all");
    const all = (await js(state)).shown.length;
    await js(type("halloween"));
    const one = await js(state);
    await js(type("zzzz"));
    const none = await js(state);
    await js(type(""));
    const back = await js(state);
    return all > 50 && one.shown.join() === "Seasonal shelves" && one.found === "1 found" && !one.none &&
      none.none && !none.shown.length && back.shown.length === all && !back.none ? true : { all, one, none, back: back.shown.length };
  },
  async "Enter opens the first match, at the setting"({ go, js, sleep }) {
    await go("/settings/all");
    await js(type("halloween"));
    await js(`document.getElementById("settings-find").requestSubmit()`);
    await sleep(2500);
    const at = await js(`({ url: location.pathname + location.hash, open: document.getElementById("seasonal")?.open })`);
    return at.url === "/rules/household#seasonal" && at.open ? true : at;
  },
};
