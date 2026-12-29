// What goes first: a rule can be added and removed, and the order arrives
// after the page.
export default {
  async "a rule is added, the order loads, and the rule is removed"({ go, js, sleep }) {
    await go("/settings/what-goes-first?about=added");
    await js(`{ document.querySelector("#rule-days").value = "180"; document.querySelector("#add-rule form").requestSubmit(); }`);
    await sleep(3000);
    const added = await js(`document.querySelector("#rules").innerText`);
    let order = "";
    for (let i = 0; i < 20 && !order; i++) {
      await sleep(500);
      order = await js(`document.querySelector("late-part .card")?.innerText || ""`);
    }
    await js(`document.querySelector("#rules form").requestSubmit()`);
    await sleep(3000);
    const left = await js(`document.querySelector("#rules").innerText`);
    return added.includes("Keep 6 months longer") && order.length > 0 && left.includes("None yet") ? true : { added, order, left };
  },
};
