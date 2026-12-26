// <title-picks>: the titles in Library and the bar that acts on the ticked
// ones. The bar shows while something's ticked, with how many and what they'd
// free; without script it's simply always there. Its buttons (and a row's
// Keep) work in place: only the titles they changed are redrawn, so the
// scroll, the pages loaded so far and other ticks stay. If the background
// request fails, the form is sent the usual way.
(function () {
  // Each title asked for back is an id in the address, which has a limit;
  // more than this at once and the page loads again instead.
  var IN_PLACE = 60;

  function size(bytes) {
    var units = ["B", "KB", "MB", "GB", "TB"], n = 0;
    while (bytes >= 1024 && n < units.length - 1) { bytes /= 1024; n++; }
    return (n < 3 ? Math.round(bytes) : bytes.toFixed(1)) + " " + units[n];
  }

  class TitlePicks extends HTMLElement {
    connectedCallback() {
      if (this.started) return;
      this.started = true;
      this.addEventListener("change", () => this.count());
      this.addEventListener("submit", (event) => this.send(event), true);
      this.addEventListener("click", (event) => {
        if (!event.target.closest("[data-picks-clear]")) return;
        this.ticked().forEach((box) => { box.checked = false; });
        this.count();
        var first = this.querySelector("[name=media_id]");
        if (first) first.focus({ preventScroll: true });
      });
      this.count();
    }

    ticked() {
      return Array.from(this.querySelectorAll("[name=media_id]:checked"));
    }

    count() {
      var bar = this.querySelector(".pick-bar");
      if (!bar) return;
      var picked = this.ticked();
      var frees = picked.reduce(function (sum, box) { return sum + Number(box.dataset.frees); }, 0);
      bar.querySelector("[data-picks-clear]").hidden = false;
      bar.classList.toggle("is-idle", !picked.length);
      bar.querySelector(".pick-count").textContent = picked.length
        ? picked.length + " picked · frees " + size(frees) : "";
    }

    async send(event) {
      var form = event.target, button = event.submitter;
      var ids = form.dataset.title ? [form.dataset.title] : this.ticked().map((box) => box.value);
      if (event.defaultPrevented || !ids.length || ids.length > IN_PLACE) return;
      event.preventDefault();
      if (this.busy) return;
      this.busy = true;
      var here = new URLSearchParams();
      if (this.dataset.view) here.set("view", this.dataset.view);
      ids.forEach(function (id) { here.append("only", id); });
      var action = (button && button.getAttribute("formaction")) || form.action;
      var data = new FormData(form, button || undefined);
      data.set("back", location.pathname + "?" + here);
      form.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
      if (button) button.classList.add("is-busy");
      try {
        var response = await fetch(action, { method: "POST", body: data });
        if (!response.ok) throw new Error(response.status);
        if (new URL(response.url).pathname !== location.pathname) { location.assign(response.url); return; }
        this.show(window.curatarrSwap.page(await response.text()), ids);
      } catch (_error) {
        if (button && button.getAttribute("formaction")) form.action = action;
        HTMLFormElement.prototype.submit.call(form);
        return;
      }
      form.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
      if (button) button.classList.remove("is-busy");
      this.busy = false;
    }

    show(page, ids) {
      page.querySelectorAll("main > .alert:not([id])").forEach(function (alert) {
        var kind = (alert.className.match(/alert-(\w+)/) || [])[1];
        window.curatarrNote(alert.textContent.trim(), kind, 8000);
      });
      var open = this.querySelector(":popover-open");
      if (open) open.hidePopover();
      var focus = null;
      ids.forEach((id) => {
        var which = '[data-title="' + CSS.escape(id) + '"]:not(form)';
        var old = this.querySelector(which), fresh = page.querySelector(which);
        if (!old) return;
        if (fresh) {
          fresh = document.adoptNode(fresh);
          old.replaceWith(fresh);
          focus = focus || fresh.querySelector("a[href]");
        } else old.remove();
      });
      [".app-nav-desktop", ".app-tabbar"].forEach(function (menu) {
        var now = document.querySelector(menu), next = page.querySelector(menu);
        if (now && next) now.replaceWith(document.adoptNode(next));
      });
      this.count();
      if (focus) focus.focus({ preventScroll: true });
    }
  }

  if (!customElements.get("title-picks")) customElements.define("title-picks", TitlePicks);
})();
