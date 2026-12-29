// Does it all work?: the results arrive after the page, fit a phone, and say
// in words how each step went.
export default {
  async "the check fills in on a phone and offers a fix"({ go, js, send, sleep }) {
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 900, deviceScaleFactor: 1, mobile: true });
      await go("/works");
      for (let i = 0; i < 60 && !(await js(`document.querySelectorAll(".works-row").length`)); i++) await sleep(250);
      const seen = await js(`({ rows: document.querySelectorAll(".works-row").length, words: [...document.querySelectorAll(".works-row .badge")].every(b => b.textContent.trim()),
        fix: document.querySelectorAll(".works-row form button").length, busy: document.querySelector("late-part").getAttribute("aria-busy"),
        wide: document.documentElement.scrollWidth > 320 })`);
      return (seen.rows > 5 && seen.words && seen.fix >= 1 && !seen.busy && !seen.wide) || seen;
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
  },
};
