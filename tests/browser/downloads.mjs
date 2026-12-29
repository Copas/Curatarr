// Library → Downloads refreshes its list in place, but not under someone
// who's deciding about a download.
export default {
  async "the list refreshes itself, and waits for a question to be answered"({ go, js, sleep }) {
    await go("/downloads");
    const mark = `document.querySelector(".download h3").dataset.old = "1"`;
    const old = `Boolean(document.querySelector(".download h3").dataset.old)`;
    await js(`{ ${mark}; document.querySelector("live-downloads").last = null; document.querySelector(".download button[commandfor]").click(); }`);
    await sleep(7000);
    const asked = await js(old);
    await js(`{ document.querySelector(":popover-open").hidePopover(); document.activeElement.blur(); }`);
    await sleep(7000);
    const after = await js(old);
    const bar = await js(`document.querySelector(".download progress").value`);
    return asked && !after && bar === 75 ? true : { asked, after, bar };
  },
};
