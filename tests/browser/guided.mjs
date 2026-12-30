// Guided setup: every step fits a phone and has a name for each box, a wrong
// answer keeps what was typed, and "Another one" asks for the site's address.
const STEPS = ["jellyfin", "want", "apps", "folders", "usenet", "provider", "site", "quality", "space", "people", "finish"];
export default {
  async "every step fits a phone, with a name on every box"({ go, js, send }) {
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 900, deviceScaleFactor: 1, mobile: true });
      for (const step of STEPS) {
        await go(`/start/${step}`);
        const seen = await js(`({ title: document.querySelector("#guided-title")?.textContent.trim(), wide: document.documentElement.scrollWidth > 320,
          unnamed: [...document.querySelectorAll(".guided :is(input:not([type=hidden]), select)")].filter(b => !b.labels.length).map(b => b.name) })`);
        if (!seen.title || seen.wide || seen.unnamed.length) return { step, ...seen };
      }
      return true;
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
  },
  async "another site asks for its address"({ go, js }) {
    await go("/start/site");
    const shown = `document.querySelector(".guided-other")?.checkVisibility()`;
    if (await js(shown)) return "asked before it was needed";
    await js(`document.querySelector("#g-site").value = "other"`);
    return (await js(shown)) || "not asked";
  },
};
