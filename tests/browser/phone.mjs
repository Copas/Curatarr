// On a phone: the browser's bar matches the header, a table that scrolls
// sideways shows a shadow at the edge there's more beyond, and no field is
// small enough that Safari on an iPhone zooms in when it's tapped.
export default {
  async "the browser's bar follows the scheme"({ go, js, send }) {
    const out = {};
    for (const scheme of ["light", "dark"]) {
      await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: scheme }] });
      await go("/");
      out[scheme] = await js(`(() => { const m = [...document.querySelectorAll('meta[name=theme-color]')].find(m => !m.media || matchMedia(m.media).matches);
        return [m && m.content, getComputedStyle(document.querySelector('.app-header')).backgroundColor]; })()`);
    }
    return out.light[0] === "#ffffff" && out.dark[0] === "#172431" ? true : out;
  },
  async "a table that scrolls sideways shows where there's more"({ go, js, send, sleep }) {
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: true });
    await go("/operations");
    // no page needs it with the demo's data: one long cell makes a wide table
    await js("{ const c = document.querySelector('.table-responsive td, .table-responsive th'); c.textContent = 'wide '.repeat(60); c.style.whiteSpace = 'nowrap'; }");
    const edges = (x) => js(`(async () => { const t = [...document.querySelectorAll('.table-responsive')].find(t => t.scrollWidth > t.clientWidth);
      if (!t) return 'no table wider than the screen';
      t.scrollLeft = ${x}; await new Promise(r => setTimeout(r, 400));
      return [+getComputedStyle(t, '::before').opacity, +getComputedStyle(t, '::after').opacity]; })()`);
    const start = await edges(0), end = await edges(100000);
    await send("Emulation.clearDeviceMetricsOverride");
    return start[0] === 0 && start[1] === 1 && end[0] === 1 && end[1] === 0 ? true : { start, end };
  },
  async "no field is small enough to make an iPhone zoom in"({ go, js, send }) {
    await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 1 });
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 900, deviceScaleFactor: 1, mobile: true });
    const small = {};
    try {
      await go("/");
      if (!(await js("matchMedia('(pointer: coarse)').matches"))) return "touch emulation didn't take";
      const title = await js("(document.querySelector('a[href^=\"/titles/\"]') || {}).getAttribute?.('href')");
      for (const page of ["/", "/settings", "/settings/all", "/library/posters", title].filter(Boolean)) {
        await go(page);
        const found = await js(`[...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=range]), select, textarea')]
          .map(f => [f.name || f.className, parseFloat(getComputedStyle(f).fontSize)]).filter(([, size]) => size < 16)`);
        if (found.length) small[page] = found;
      }
    } finally {
      await send("Emulation.setTouchEmulationEnabled", { enabled: false });
      await send("Emulation.clearDeviceMetricsOverride");
    }
    return Object.keys(small).length ? small : true;
  },
  async "tabs keep their full names and fit on a small phone"({ go, js, send }) {
    const names = `[...document.querySelectorAll(".section-nav-fit a")].map(a => a.innerText.trim())`;
    const bad = {};
    try {
      for (const page of ["/titles", "/chapters"]) {
        await send("Emulation.clearDeviceMetricsOverride");
        await go(page);
        const wide = await js(names);
        await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 800, deviceScaleFactor: 1, mobile: true });
        await go(page);
        const narrow = await js(names);
        const fits = await js(`(() => { const n = document.querySelector(".section-nav-fit"); return n.scrollWidth <= n.clientWidth && [...n.children].every(a => a.scrollWidth <= a.clientWidth); })()`);
        // someone's larger text: a second line, never cut off or off the screen
        const large = await js(`(() => { const n = document.querySelector(".section-nav-fit"); n.querySelectorAll("a").forEach(a => { a.style.fontSize = "22px"; });
          return n.scrollWidth <= n.clientWidth && [...n.children].every(a => a.scrollWidth <= a.clientWidth && a.getBoundingClientRect().right <= innerWidth); })()`);
        if (!wide.length || String(wide) !== String(narrow) || !fits || !large) bad[page] = { wide, narrow, fits, large };
      }
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
    return Object.keys(bad).length ? bad : true;
  },
  async "no page is wider than a phone"({ go, js, send }) {
    const wide = {}, links = (part) => js(`[...new Set([...document.querySelectorAll(':is(${part}) a[href^="/"]')].map(a => a.getAttribute("href").split("#")[0]))]`);
    await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 1 });
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 900, deviceScaleFactor: 1, mobile: true });
      const pages = new Set(["/", "/todo", "/more", "/settings/all"]);
      for (const from of ["/more", "/titles", "/chapters", "/settings", "/library/posters"]) {
        pages.add(from);
        await go(from);
        for (const href of await links("nav, main .section-nav, main .list-group")) if (!/logout|login|download|export|\?/.test(href)) pages.add(href);
      }
      // a film and a show: their pages have different actions
      for (const type of ["movie", "series"]) {
        await go(`/titles?type=${type}`);
        const [first] = (await links("main")).filter((h) => /^\/titles\/[^/?]+$/.test(h));
        if (!first) return `no ${type} to look at`;
        pages.add(first);
        if (type === "series") pages.add(`${first}/shrink`);
      }
      pages.add("/add?q=demo");
      pages.add("/history/watched");
      pages.add("/titles?view=map");
      pages.add("/titles?view=space");
      for (const page of pages) {
        await go(page);
        await js("document.querySelectorAll('main details').forEach(d => { d.open = true; })"); // what's folded away counts too
        const over = await js(`(() => { const past = [...document.querySelectorAll("main *")].filter(e => {
            const r = e.getBoundingClientRect(); if (!r.width || r.right <= 321) return false;
            for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (getComputedStyle(p).overflowX !== "visible") return false;
            return true; });
          return document.documentElement.scrollWidth > 320 || past.length ? past.slice(0, 4).map(e => e.tagName + "." + e.className + " " + Math.round(e.getBoundingClientRect().right)) : null; })()`);
        if (over) wide[page] = over;
      }
    } finally {
      await send("Emulation.setTouchEmulationEnabled", { enabled: false });
      await send("Emulation.clearDeviceMetricsOverride");
    }
    return Object.keys(wide).length ? wide : true;
  },
};
