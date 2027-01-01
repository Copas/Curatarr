// Library -> Map: the blocks' areas match their sizes, a title shows its card,
// a show opens into seasons, Back and Escape lead out, and arrows move.
const blocks = `[...document.querySelectorAll(".map-block")]`;
const until = async (js, sleep, test) => { for (let n = 0; n < 50; n++) { if (await js(test)) return true; await sleep(150); } return false; };
const crumb = `document.querySelector(".map-crumbs [aria-current]")?.textContent || ""`;
const remove = `form[action$='/leaving-soon']`, shrink = `form[action$='/shrink/shrink']`;

export default {
  async "blocks are to scale, inside the map and never overlap"({ go, js, sleep }) {
    await go("/titles?view=map");
    if (!(await until(js, sleep, `${blocks}.length > 2`))) return "not drawn";
    const r = await js(`(() => {
      const map = document.querySelector("space-map"), all = map.blocks.filter((b) => !b.el.matches(".map-head, .map-rest"));
      const box = (b) => ({ x: parseFloat(b.el.style.left), y: parseFloat(b.el.style.top), w: parseFloat(b.el.style.width) + 1.5, h: parseFloat(b.el.style.height) + 1.5 });
      const W = map.stage.clientWidth + 1, H = map.stage.clientHeight + 1;
      let over = 0, out = 0; const scale = {};
      all.forEach((a, i) => {
        const p = box(a); if (p.x + p.w > W || p.y + p.h > H || p.x < 0 || p.y < 0) out++;
        const group = a.el.closest("[role=group]")?.getAttribute("aria-label") || "";
        (scale[group] = scale[group] || []).push((p.w * p.h) / a.node.size);
        all.slice(i + 1).forEach((b) => { const q = box(b); if (p.x + p.w > q.x + .1 && q.x + q.w > p.x + .1 && p.y + p.h > q.y + .1 && q.y + q.h > p.y + .1) over++; });
      });
      const off = Object.values(scale).some((s) => Math.max(...s) / Math.min(...s) > 1.02);
      return { n: all.length, over, out, off, legend: document.querySelector(".map-legend").children.length, stops: ${blocks}.filter((b) => b.tabIndex === 0).length };
    })()`);
    return r.n > 1 && !r.over && !r.out && !r.off && r.legend > 0 && r.stops === 1 ? true : r;
  },
  async "a show's card, its seasons, and the way back"({ go, js, sleep }) {
    await go("/titles?view=map&type=series");
    await until(js, sleep, `${blocks}.length > 0`);
    const start = await js(crumb);
    await js(`document.querySelector("space-map").blocks.find((b) => b.node.id).el.click()`);
    if (!(await until(js, sleep, `!document.querySelector(".map-card").hidden`))) return "no card";
    const name = await js(`document.querySelector(".map-card h2 a").textContent`);
    await js(`document.querySelector("[data-map-seasons]").click()`);
    const opened = await until(js, sleep, `${blocks}.some((b) => b.title.startsWith("Season"))`);
    const inside = await js(crumb), closed = await js(`document.querySelector(".map-card").hidden`);
    await js("history.back()");
    const back = await until(js, sleep, `(${crumb}) === ${JSON.stringify(start)}`);
    return opened && closed && inside.includes(name.replace(/ \(\d+\)$/, "")) && back ? true : { start, name, opened, closed, inside, back };
  },
  async "arrows move between blocks and Escape closes the card"({ go, js, send, sleep }) {
    await go("/titles?view=map");
    await until(js, sleep, `${blocks}.length > 2`);
    const press = async (key) => { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key, code: key, windowsVirtualKeyCode: { ArrowDown: 40, Escape: 27 }[key] }); };
    await js(`document.querySelector('.map-block[tabindex="0"]').focus()`);
    const from = await js("document.activeElement.dataset.n");
    await press("ArrowDown");
    const to = await js("document.activeElement.dataset.n");
    await js(`document.querySelector("space-map").blocks.find((b) => b.node.id).el.click()`);
    await until(js, sleep, `!document.querySelector(".map-card").hidden`);
    await js(`document.querySelector('.map-block[tabindex="0"]').focus()`);
    await press("Escape");
    const hidden = await js(`document.querySelector(".map-card").hidden`);
    return from !== to && to !== undefined && hidden ? true : { from, to, hidden };
  },
  async "Shrink asks, then looks for a smaller copy in place, and can be cancelled"({ go, js, sleep }) {
    await go("/titles?view=map&type=movie");
    await until(js, sleep, `${blocks}.length > 2`);
    await js(`window.__stay = 1; document.querySelector("space-map").blocks.filter((b) => b.node.id).sort((a, b) => b.node.size - a.node.size)[0].el.click()`);
    if (!(await until(js, sleep, `document.querySelector(".map-card ${shrink}")`))) return "the biggest film has no Shrink";
    await js(`document.querySelector(".map-card ${shrink} .confirm-inline > button").click()`);
    await sleep(300);
    const asked = await js(`document.querySelector(".map-card ${shrink} .confirm-pop").matches(":popover-open")`);
    await js(`document.querySelector(".map-card ${shrink} .confirm-pop-actions button:last-child").click()`);
    const looking = await until(js, sleep, `document.querySelector(".map-card")?.innerText.includes("Looking for a smaller copy")`);
    await js(`document.querySelector('.map-card form[action$="/shrink/cancel"] button')?.click()`);
    const back = await until(js, sleep, `document.querySelector(".map-card ${shrink}")`);
    return asked && looking && back && (await js("window.__stay === 1")) ? true : { asked, looking, back };
  },
  async "Remove asks, then marks it in place"({ go, js, sleep }) {
    await go("/titles?view=map");
    await until(js, sleep, `${blocks}.length > 2`);
    const count = await js(`document.querySelector("space-map").blocks.length`);
    let form = false;
    for (let n = 0; n < count && !form; n++) {
      const picked = await js(`(() => { const b = document.querySelector("space-map").blocks[${n}]; if (!b.node.id) return ""; b.el.click(); return b.node.id; })()`);
      if (!picked) continue;
      await until(js, sleep, `document.querySelector('.map-card [data-title="${picked}"]')`);
      form = await js(`!!document.querySelector(".map-card ${remove}")`);
    }
    if (!form) return "nothing can be removed";
    await js(`window.__stay = 1; document.querySelector(".map-card ${remove} .confirm-inline > button").click()`);
    await sleep(300);
    const asked = await js(`document.querySelector(".map-card ${remove} .confirm-pop").matches(":popover-open")`);
    await js(`document.querySelector(".map-card ${remove} .confirm-pop .btn-danger").click()`);
    const marked = await until(js, sleep, `document.querySelector(".map-card")?.innerText.includes("Leaving")`);
    return asked && marked && await js("window.__stay === 1") ? true : { asked, marked, card: await js(`document.querySelector(".map-card")?.innerText`) };
  },
};
