// A button or field beside another lines up with it: their middles or their
// feet match. Checked where they share a row, at two widths.
const PAGES = ["/history", "/history/watched", "/cleanup-preview", "/library/posters/workers", "/library/posters/generate", "/library/posters/batches",
  "/settings", "/titles", "/titles?view=space", "/titles?view=map", "/shows/reset-unwatched", "/settings/what-goes-first", "/add?q=demo"];
const FIND = `(() => {
  const fields = "input:not([type=hidden], [type=checkbox], [type=radio], [type=range]), select";
  const all = [...document.querySelectorAll("main :is(" + fields + ", button, a.btn)")].filter(e => e.checkVisibility() && e.getBoundingClientRect().height > 20 && !e.closest("dialog, [popover], td"));
  const bad = [];
  all.forEach((a, i) => all.slice(i + 1).forEach((b) => {
    const row = a.closest("form, .row, .d-flex");
    if (!row || !row.contains(b) || !(a.matches(fields) || b.matches(fields))) return;
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (Math.min(p.right, q.right) > Math.max(p.left, q.left) || Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) <= 4) return;
    const feet = Math.abs(p.bottom - q.bottom), middles = Math.abs(p.top + p.bottom - q.top - q.bottom) / 2;
    if (feet > 1.5 && middles > 1.5) bad.push([a.name || a.textContent.trim().slice(0, 25), b.name || b.textContent.trim().slice(0, 25), Math.round(q.bottom - p.bottom)]);
  }));
  return bad.slice(0, 5);
})()`;
export default {
  async "buttons and fields side by side line up"({ go, js, send, sleep }) {
    const bad = {};
    try {
      for (const width of [1280, 820]) {
        await send("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: false });
        for (const page of PAGES) {
          await go(page);
          await js("document.querySelectorAll('main details').forEach(d => d.open = true)");
          await sleep(100);
          const found = await js(FIND);
          if (found.length) bad[`${page} at ${width}`] = found;
        }
      }
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
    return Object.keys(bad).length ? bad : true;
  },
};
