// Pick a copy: the list arrives after the page, fits a phone, and a copy the
// app would refuse says why and can still be picked.
export default {
  async "a copy can be picked from the list on a phone"({ go, js, send, sleep }) {
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 900, deviceScaleFactor: 1, mobile: true });
      await go("/titles?type=movie");
      const film = await js(`[...document.querySelectorAll('main a[href^="/titles/"]')].map(a => a.getAttribute("href")).find(h => h.split("/").length === 3 && !h.includes("?"))`);
      if (!film) return "no film to look at";
      await go(film);
      const link = await js(`document.querySelector('.action-row a[href$="/copies"]')?.getAttribute("href")`);
      if (!link) return "no way in from the film's page";
      await go(link);
      for (let i = 0; i < 40 && !(await js(`document.querySelectorAll(".copy-row").length`)); i++) await sleep(250);
      const list = await js(`({ rows: document.querySelectorAll(".copy-row").length, why: document.querySelectorAll(".copy-row .text-warning").length,
        busy: document.querySelector("late-part").getAttribute("aria-busy"), wide: document.documentElement.scrollWidth > 320 })`);
      if (list.rows !== 4 || list.why !== 2 || list.busy || list.wide) return list;
      await js(`{ const row = [...document.querySelectorAll(".copy-row")].at(-1); row.querySelector("button[commandfor]")?.click(); }`);
      await sleep(300);
      return (await js(`Boolean(document.querySelector(".confirm-pop:popover-open button.btn-primary"))`)) || "nothing asked first";
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
  },
};
