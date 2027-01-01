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
};
