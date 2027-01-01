// A title's pictures as one set (<title-pictures>): giving it to someone,
// taking it away, Reset and Put them back all happen on the page, by
// keyboard too, and nothing else on the page is touched.
const pressed = `Object.fromEntries([...document.querySelectorAll('.person-chip')].map(b => [b.textContent.trim(), b.getAttribute('aria-pressed')]))`;
const press = (label) => `(() => { const b = [...document.querySelectorAll('title-pictures button')].find(b => b.textContent.trim() === ${JSON.stringify(label)}); if (!b) return false; b.focus(); b.click(); return true; })()`;

export default {
  async "pictures go on and off as one set, in place"({ go, js, sleep }) {
    await go("/titles");
    const title = await js(`document.querySelector('a[href^="/titles/"]:not([href*="?"])').getAttribute('href')`);
    await go(title);
    // Two pictures each for two people, uploaded as the page does.
    const made = await js(`(async () => {
      const form = document.querySelector('title-pictures [data-upload]');
      const people = [...form.elements.for.options].filter(o => o.value && o.value !== 'set').slice(0, 2);
      for (const [kind, w, h, colour] of [['Primary', 400, 600, '#a33'], ['Thumb', 640, 360, '#33a']]) {
        const c = document.createElement('canvas'); c.width = w; c.height = h;
        const x = c.getContext('2d'); x.fillStyle = colour; x.fillRect(0, 0, w, h);
        const blob = await new Promise(r => c.toBlob(r, 'image/png'));
        for (const who of people) {
          const data = new FormData(form); data.set('poster', blob, 'x.png'); data.set('kind', kind); data.set('for', who.value);
          await fetch(form.action, { method: 'POST', body: data });
        }
      }
      return people.map(o => o.textContent.replace('Only for ', ''));
    })()`);
    await go(title);
    const first = made[0], second = made[1];
    const start = await js(pressed);
    const sets = await js("document.querySelectorAll('.picture-set').length");
    await js("window.__stay = 1; document.querySelector('title-pictures').scrollIntoView({ block: 'center', behavior: 'instant' })");
    await sleep(600); // what loads late above it has
    const top = `[...document.querySelectorAll('.person-chip')].find(b => b.textContent.trim() === ${JSON.stringify(first)}).getBoundingClientRect().top`;
    const at = await js(top);
    const until = async (test) => { for (let n = 0; n < 40; n++) { if (await js(test)) return true; await sleep(150); } return false; };
    await js(press(first));
    const taken = await until(`(${pressed})[${JSON.stringify(first)}] === 'false'`);
    const after = await js(`({ on: ${pressed}, stay: window.__stay === 1, moved: Math.abs(${top} - ${at}), focus: document.activeElement.textContent.trim(), said: document.querySelector('[data-said]').textContent })`);
    await js(press("Everyone else"));
    await sleep(300);
    await js(press("Reset to the originals"));
    const reset = await until(`!Object.values(${pressed}).includes('true') && document.querySelector('title-pictures').textContent.includes('Put them back')`);
    await js(press("Put them back"));
    const back = await until(`(${pressed})[${JSON.stringify(second)}] === 'true'`);
    const stay = await js("window.__stay === 1");
    return sets === 1 && start[first] === "true" && start[second] === "true" && taken && after.on[second] === "true" && after.stay && after.moved < 3 &&
      after.focus === first && reset && back && stay ? true : { made, sets, start, taken, after, reset, back, stay };
  },
};
