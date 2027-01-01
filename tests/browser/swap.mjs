export default {
  async "every page loads with the helper and no errors"({ go, js }) {
    for (const path of ["/", "/titles", "/search?q=the", "/chapters", "/chapters/problems",
                        "/library/posters/gallery", "/settings"]) {
      await go(path);
      const ok = await js("typeof window.curatarrSwap === 'object' && document.styleSheets.length > 0");
      if (ok !== true) return `${path}: helper missing`;
      const styled = await js("getComputedStyle(document.body).fontFamily.includes('system-ui') || getComputedStyle(document.querySelector('.btn') || document.body).borderRadius !== ''");
      if (styled !== true) return `${path}: Bootstrap not applied`;
    }
    return true;
  },

  async "the stylesheets come from Curatarr itself, in layers"({ go, js }) {
    await go("/");
    const hrefs = await js("[...document.querySelectorAll('link[rel=stylesheet]')].map(l => new URL(l.href).origin === location.origin)");
    if (!hrefs.length || hrefs.includes(false)) return hrefs;
    return await js("[...document.styleSheets].some(s => s.href && s.href.includes('ui.css') && [...s.cssRules].some(r => r instanceof CSSLayerStatementRule))");
  },

  async "the check refuses inline script, passes plain HTML"({ go, js }) {
    await go("/");
    const r = await js(`(() => {
      const out = {};
      try { curatarrSwap.page('<img src="x" onerror="alert(1)">'); out.handler = 'let through'; } catch (e) { out.handler = 'refused'; }
      try { curatarrSwap.page('<a href="javascript:alert(1)">x</a>'); out.link = 'let through'; } catch (e) { out.link = 'refused'; }
      out.plain = curatarrSwap.element('<p class="x">Turn it on = off</p>').className;
      out.row = curatarrSwap.element('<tr><td>1</td></tr>', document.createElement('tr')).tagName;
      out.trusted = !!window.trustedTypes;
      return out;
    })()`);
    return r.handler === "refused" && r.link === "refused" && r.plain === "x" && r.row === "TR" ? true : r;
  },

  async "Library filters as you type, without reloading"({ go, js, sleep }) {
    await go("/titles");
    const before = await js("window.__stay = 1; document.querySelectorAll('#title-results a').length");
    await js("{ const q = document.getElementById('title-search'); q.value = 'zzzz-nothing'; q.dispatchEvent(new Event('input', {bubbles: true})) }");
    await sleep(1200);
    const after = await js("({stayed: window.__stay === 1, links: document.querySelectorAll('#title-results a').length, url: location.search})");
    if (!after.stayed) return "page reloaded";
    if (!(before > 0 && after.links < before && after.url.includes("zzzz"))) return { before, after };
    await js("{ const q = document.getElementById('title-search'); q.value = ''; q.dispatchEvent(new Event('input', {bubbles: true})) }");
    await sleep(1200);
    const back = await js("document.querySelectorAll('#title-results a').length");
    return back === before ? true : { before, back };
  },

  async "Search fills in What was said"({ go, js, sleep }) {
    await go("/search?q=the");
    for (let i = 0; i < 20; i++) {
      const text = await js("(document.getElementById('said') || {}).textContent || ''");
      if (text.includes("Couldn't search")) return "failed: " + text.trim().slice(0, 120);
      const loading = await js("!!document.querySelector('#said [data-said], #said .spinner-border') || (document.getElementById('said')||{}).dataset?.said !== undefined && (document.getElementById('said').textContent.trim() === '' || /Searching|Looking/.test(document.getElementById('said').textContent))");
      if (!loading) return true;
      await sleep(500);
    }
    return "still loading after 10 s: " + (await js("document.getElementById('said').innerText.slice(0, 200)"));
  },

  async "Care's activity card redraws in place, keeping open sections"({ go, js, sleep }) {
    await go("/chapters");
    const r = await js(`(async () => {
      window.__stay = 1;
      const card = document.getElementById('chapter-activity');
      const d = card.querySelector('details[id]');
      if (d) d.open = !d.open;
      const wanted = d ? d.open : null;
      const fresh = await curatarrSwap.redraw(card, card.dataset.refreshUrl);
      const again = document.getElementById('chapter-activity');
      const d2 = d ? again.querySelector('#' + CSS.escape(d.id)) : null;
      return { replaced: fresh === again && again !== card, kept: d ? d2.open === wanted : 'no details', stayed: window.__stay === 1,
               times: again.querySelectorAll('time[data-style]').length };
    })()`);
    await sleep(6000); // the card's own poll runs once meanwhile
    const later = await js("window.__stay === 1 && !!document.getElementById('chapter-activity')");
    return r.replaced && r.kept !== false && r.stayed && later ? true : { r, later };
  },

  async "Home's buttons work in place, the menu's number with them"({ go, js, sleep }) {
    await go("/");
    const form = await js("!!document.querySelector('[data-live-page] form[action$=\"/search\"]')");
    if (!form) return "no in-place button on Home";
    await js("window.__stay = 1; document.querySelectorAll('.app-nav-desktop, .app-tabbar').forEach(n => n.dataset.old = '1'); window.scrollTo(0, 300); document.querySelector('[data-live-page] form[action$=\"/search\"]').requestSubmit()");
    await sleep(2500);
    const r = await js("({stayed: window.__stay === 1, notes: [...document.querySelectorAll('.artwork-note')].map(n => n.textContent), busy: document.querySelectorAll('[aria-busy=true]').length, live: !!document.querySelector('[data-live-page]'), stale: document.querySelectorAll('[data-old]').length, menu: !!document.querySelector('.app-nav-desktop .active')})");
    return r.stale === 0 && r.menu && r.stayed && r.live && r.busy === 0 && r.notes.length > 0 ? true : r;
  },

  async "To do: a row goes when it's settled, and an open Why stays with its own row"({ go, js, sleep }) {
    await go("/todo?show=space");
    const before = await js(`(() => { window.__stay = 1; const rows = [...document.querySelectorAll('.todo-item')];
      const keep = rows.findIndex(r => r.querySelector('form[action$="/keep"]'));
      const open = rows.slice(keep + 1).find(r => r.querySelector('.todo-why')); if (keep < 0 || !open) return null;
      open.querySelector('.todo-why').open = true;
      const form = rows[keep].querySelector('form[action$="/keep"]');
      const out = { rows: rows.length, open: open.querySelector('.todo-why').id, action: form.getAttribute('action'), count: document.querySelector('.app-nav-desktop .nav-badge').textContent };
      form.requestSubmit(); return out; })()`);
    if (!before) return "fewer than two titles on To do";
    for (let n = 0; n < 40 && await js(`!!document.querySelector('form[action="${before.action}"]')`); n++) await sleep(200);
    const after = await js(`({ stayed: window.__stay === 1, rows: document.querySelectorAll('.todo-item').length, open: [...document.querySelectorAll('.todo-why[open]')].map(d => d.id).join(),
      gone: !document.querySelector('form[action="${before.action}"]'), count: document.querySelector('.app-nav-desktop .nav-badge')?.textContent || 0, path: location.pathname + location.search })`);
    return after.stayed && after.gone && after.rows === before.rows - 1 && after.open === before.open && +after.count === +before.count - 1 && after.path === "/todo?show=space" ? true : { before, after };
  },

  async "Library: ticked titles are kept for good in place, and other ticks stay"({ go, js, sleep }) {
    await go("/titles?view=space&show=&sort=title");
    const before = await js(`(() => { window.__stay = 1; const boxes = [...document.querySelectorAll('[name=media_id]')]; if (boxes.length < 3) return null;
      const idle = document.querySelector('.pick-bar').checkVisibility(); boxes[1].click();
      const out = { idle, shown: document.querySelector('.pick-bar').checkVisibility(), says: document.querySelector('.pick-count').textContent, id: boxes[1].value, rows: document.querySelectorAll('[data-title]:not(form)').length };
      document.querySelector('.pick-bar [formaction$="/never-remove"]').click(); boxes[2].click(); window.__other = boxes[2].value; return out; })()`);
    if (!before) return "fewer than three titles to tick";
    const row = `document.querySelector('tr[data-title="${before.id}"]')`;
    for (let n = 0; n < 40 && !(await js(`${row}.textContent.includes('Never removed')`)); n++) await sleep(200);
    await sleep(200);
    const after = await js(`({ stayed: window.__stay === 1, tick: !!${row}.querySelector('[name=media_id]'), kept: ${row}.textContent.includes('Never removed'), focus: ${row}.contains(document.activeElement),
      other: document.querySelector('[name=media_id][value="' + window.__other + '"]').checked, rows: document.querySelectorAll('[data-title]:not(form)').length, says: document.querySelector('.pick-count').textContent, path: location.search })`);
    return !before.idle && before.shown && /^1 picked · frees .*B$/.test(before.says) && after.stayed && after.kept && !after.tick && after.focus && after.other && after.rows === before.rows && after.says.startsWith("1 picked") && !after.path.includes("only") ? true : { before, after };
  },

  async "Library's ready-made lists and headings order it, and follow the filters"({ go, js, sleep }) {
    await go("/titles?view=space");
    const list = `[...document.querySelectorAll('[aria-label="Ready-made lists"] a')].find(a => a.textContent.trim().startsWith('Never watched'))`;
    const first = await js(`({ href: ${list}?.getAttribute('href'), many: ${list}?.querySelector('.chip-note').textContent })`);
    if (!first.href) return "no ready-made lists";
    await go(first.href);
    const never = await js(`({ on: ${list}.getAttribute('aria-current'), sorted: document.querySelector('[aria-sort]')?.textContent.trim(),
      seen: [...document.querySelectorAll('tr[data-title] [data-label="Last watched"]')].filter(c => c.textContent.trim() !== 'Nobody yet').length })`);
    await js(`(() => { const s = document.querySelector('#title-filter [name=type]'); s.value = 'movie'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    const typed = `${list}?.getAttribute('href').includes('type=movie')`;
    for (let n = 0; n < 40 && !(await js(typed)); n++) await sleep(200);
    return never.on === "page" && never.sorted === "On disk" && !never.seen && (await js(typed)) ? true : { first, never };
  },

  async "every ready-made list is in sight, on a second line if need be"({ go, js }) {
    await go("/titles?view=space");
    const r = await js(`(() => { const row = document.querySelector('[aria-label="Ready-made lists"]'), edge = row.getBoundingClientRect().right + 1, all = [...row.children]; return { n: all.length, wide: row.scrollWidth > row.clientWidth + 1, cut: all.filter((a) => a.getBoundingClientRect().right > edge).length }; })()`);
    return r.n === 5 && !r.wide && !r.cut ? true : r;
  },

  async "Library by space keeps loading rows as you scroll"({ go, js, sleep }) {
    await go("/titles?view=space&show=&sort=title");
    const count = "document.querySelectorAll('tr[data-title]').length", before = await js(count);
    await js("window.scrollTo(0, document.body.scrollHeight)");
    for (let n = 0; n < 25 && (await js(count)) === before; n++) await sleep(200);
    const after = await js(count);
    return after > before && (await js("new Set([...document.querySelectorAll('tr[data-title]')].map(r => r.dataset.title)).size")) === after ? true : { before, after };
  },
  async "History's filters apply as they're changed"({ go, js, sleep }) {
    await go("/history/watched");
    const choose = (name, value) => js(`(() => { const s = document.querySelector('[data-filters] [name=${name}]'); s.value = ${value} || [...s.options].at(-1).value; s.dispatchEvent(new Event('change', { bubbles: true })); return s.selectedOptions[0].textContent; })()`);
    const before = await js("window.__stay = 1, document.querySelector('[data-totals] strong').textContent");
    const who = await choose("person", "''");
    await sleep(700);
    const watched = await js("({ stayed: window.__stay === 1, shown: document.querySelector('[data-totals] strong').textContent, button: document.querySelector('[data-filters] button').checkVisibility(), query: location.search })");
    await go("/history");
    await js("document.querySelector('#history-filters').open = true");
    const rows = "document.querySelectorAll('#history-results tbody tr').length";
    const all = await js(rows);
    await js("{ const q = document.querySelector('[data-filters] [name=q]'); q.value = 'no such title'; q.dispatchEvent(new Event('input', { bubbles: true })); }");
    await sleep(900);
    const few = await js(rows);
    return before === "Everyone" && who !== before && watched.shown === who && watched.stayed && !watched.button && watched.query.includes("person=") && all > 1 && few === 1
      ? true : { before, who, watched, all, few };
  },
};
