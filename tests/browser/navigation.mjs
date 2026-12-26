async function pointAt(js, send, sleep, selector) {
  const box = await js(`(() => { const r = document.querySelector('${selector}').getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()`);
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: box.x, y: box.y });
  await sleep(1500);
  return box;
}
export default {
  async "pointing at a link fetches it; clicking opens the early copy"({ go, js, send, sleep }) {
    await go("/");
    const box = await pointAt(js, send, sleep, '.app-nav-desktop a[href="/titles"]');
    await send("Input.dispatchMouseEvent", { type: "mousePressed", x: box.x, y: box.y, button: "left", clickCount: 1 });
    await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: box.x, y: box.y, button: "left", clickCount: 1 });
    await sleep(2000);
    const r = await js("({path: location.pathname, delivery: performance.getEntriesByType('navigation')[0].deliveryType})");
    return r.path === "/titles" && r.delivery === "navigational-prefetch" ? true : r;
  },
  async "a link not pointed at isn't fetched early"({ go, js, sleep }) {
    await go("/");
    await sleep(1500);
    await js("location.href = '/chapters'");
    await sleep(2000);
    const r = await js("({path: location.pathname, delivery: performance.getEntriesByType('navigation')[0].deliveryType})");
    return r.path === "/chapters" && r.delivery === "" ? true : r;
  },
  async "pages cross-fade between each other"({ go, js }) {
    await go("/");
    const r = await js("[...document.styleSheets].some(s => { try { return [...s.cssRules].some(rule => rule.cssText.includes('@view-transition') || (rule.cssRules && [...rule.cssRules].some(x => x.cssText.includes('@view-transition')))); } catch { return false; } })");
    return r === true ? true : "no @view-transition rule";
  },
  async "a menu down the side on a wide screen, a tab bar on a narrow one"({ go, js, send }) {
    const look = `(() => { const shown = (s) => { const e = document.querySelector(s); return !!e && getComputedStyle(e).display !== 'none'; };
      const menu = document.querySelector('.app-header').getBoundingClientRect(), main = document.querySelector('main').getBoundingClientRect();
      return { side: shown('.app-nav-desktop'), tabs: shown('.app-tabbar'), clear: main.left >= menu.right - 1 || main.top >= menu.bottom - 1,
        over: document.documentElement.scrollWidth > innerWidth }; })()`;
    const out = {};
    try {
      for (const [name, width, height] of [["wide", 1280, 800], ["just wide", 992, 700], ["short", 1280, 360], ["narrow", 991, 700], ["phone", 390, 844]]) {
        await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: width < 600 });
        for (const page of ["/", "/history", "/titles", "/chapters", "/library/posters", "/rules/retention"]) {
          await go(page);
          const r = await js(look), wide = width >= 992;
          if (r.side !== wide || r.tabs === wide || !r.clear || r.over) out[name + " " + page] = r;
        }
        if (name === "short") {
          const reached = await js("(() => { const b = [...document.querySelectorAll('.theme-toggle')].find(b => b.offsetParent); b.focus(); const r = b.getBoundingClientRect(); return r.bottom <= innerHeight + 1; })()");
          if (!reached) out.short = "the foot of the menu can't be reached";
        }
      }
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
    return Object.keys(out).length ? out : true;
  },
};
