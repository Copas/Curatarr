// Downloads → Still looking: ticking all of a group, and stopping in place.
export default {
  async "a group can be ticked and stopped in place on a phone"({ go, js, send, sleep }) {
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 900, deviceScaleFactor: 1, mobile: true });
      await go("/downloads");
      const wide = await js(`document.documentElement.scrollWidth > 320`);
      if (wide) return "wider than the phone";
      await js(`{ window.sameWindow = true; document.querySelector("#looking-shows").open = true;
        document.querySelector("#look-radarr-9001").click(); document.querySelector("#looking-shows tick-all input").click(); }`);
      const ticked = await js(`document.querySelector("#look-sonarr-9100")?.checked`);
      if (!ticked) return "tick all did nothing";
      await js(`document.querySelector("#look-sonarr-9100").click()`);
      if (await js(`document.querySelector("#looking-shows tick-all input").checked`)) return "tick all didn't follow";
      // One row's own button: the other tick stays, and so does the page.
      await js(`document.querySelector("#look-sonarr-9100").closest("li").querySelector('form[action$="/stop"] button').click()`);
      for (let i = 0; i < 40 && !(await js(`Boolean(document.querySelector("#looking-stopped"))`)); i++) await sleep(250);
      const after = await js(`({ same: window.sameWindow === true, gone: !document.querySelector("#look-sonarr-9100"), kept: document.querySelector("#look-radarr-9001")?.checked })`);
      if (!after.same || !after.gone || !after.kept) return after;
      await js(`{ document.querySelector("#looking-stopped").open = true; document.querySelector("#looking-stopped button").click(); }`);
      for (let i = 0; i < 40 && !(await js(`Boolean(document.querySelector("#look-sonarr-9100"))`)); i++) await sleep(250);
      return (await js(`Boolean(document.querySelector("#look-sonarr-9100"))`)) || "it didn't come back";
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
  },
};
