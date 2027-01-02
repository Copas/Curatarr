// Settings -> Cleanup: the disk is found and shown, and a refused save keeps
// what was typed.
const value = (name) => `document.querySelector('[name="${name}"]').value`;

export default {
  async "the disk is found by itself"({ go, js, sleep }) {
    await go("/rules/retention");
    let found = "";
    for (let i = 0; i < 20 && !found.includes("free of"); i++) {
      await sleep(300);
      found = await js(`document.getElementById("disks-found").innerText`);
    }
    const path = await js(value("disk_path"));
    return found.includes("free of") && !found.includes("no disk") && path === "" ? true : { found, path };
  },
  async "a refused save keeps what was typed"({ go, js, sleep }) {
    await go("/rules/retention");
    await js(`{ const f = document.querySelector('[name="notice_days"]').form; f.elements.notice_days.value = "21"; f.elements.free_space_enabled.value = "true"; f.elements.low_free_percent.value = "5"; f.elements.critical_free_percent.value = "9"; f.requestSubmit(); }`);
    await sleep(2500);
    const after = await js(`({ said: document.querySelector(".alert-danger")?.innerText || "", days: ${value("notice_days")}, on: ${value("free_space_enabled")}, low: ${value("low_free_percent")} })`);
    await go("/rules/retention");
    const saved = await js(value("notice_days"));
    return after.said.includes("Not saved") && after.days === "21" && after.on === "true" && after.low === "5" && saved !== "21" ? true : { after, saved };
  },
  async "a test with other settings shows both, and saves nothing"({ go, js, sleep }) {
    await go("/cleanup-preview");
    const shut = await js(`document.getElementById("trial-settings").open`);
    await js(`{ const f = document.getElementById("trial"); f.elements.free.value = "5"; f.elements.purge_strategy.value = "big_shows_first"; f.elements.find.value = "demo"; f.requestSubmit(); }`);
    await sleep(3500);
    const seen = await js(`({ heads: [...document.querySelectorAll(".trial-sums thead th")].map((h) => h.innerText), picks: document.querySelectorAll(".trial-picks tbody tr").length, found: document.querySelectorAll("#found-heading + ul li").length, open: document.getElementById("trial-settings").open, use: !!document.querySelector('form[action$="/cleanup-preview/use"]'), top: document.getElementById("results").getBoundingClientRect().top < innerHeight / 2, wide: document.documentElement.scrollWidth > innerWidth })`);
    await go("/rules/retention");
    const saved = await js(value("purge_strategy"));
    return !shut && seen.heads.length === 3 && seen.picks > 0 && seen.found > 0 && seen.open && seen.use && seen.top && !seen.wide && saved !== "big_shows_first" ? true : { shut, seen, saved };
  },
  async "deleting files is asked as Yes or No"({ go, js }) {
    await go("/rules/retention");
    const asked = await js(`{ const s = document.querySelector('[name="dry_run"]'); [s.closest("label").innerText.split("\\n")[0].trim(), ...[...s.options].map((o) => o.value + "=" + o.innerText)].join("|"); }`);
    return asked === "Allow Curatarr to delete files|false=Yes|true=No" ? true : asked;
  },
};
