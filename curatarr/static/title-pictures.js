// <title-pictures>: a title's pictures as one set. Giving them to someone,
// taking them away, Reset and Put them back redraw it where it is. An upload
// loads the page again, as does everything without script.
(function () {
  class TitlePictures extends HTMLElement {
    connectedCallback() {
      if (this.started) return;
      this.started = true;
      this.addEventListener("submit", (event) => this.send(event));
    }

    async send(event) {
      var form = event.target, button = event.submitter;
      if (event.defaultPrevented || form.matches("[data-upload]")) return;
      event.preventDefault();
      if (this.sending) return;
      this.sending = true;
      var data = new FormData(form);
      if (button && button.name) data.append(button.name, button.value);
      data.set("listed", "part");
      if (button) {
        button.classList.add("is-busy");
        button.setAttribute("aria-busy", "true");
      }
      try {
        var response = await fetch(form.action, { method: "POST", body: data });
        if (!response.ok || response.redirected) throw new Error("not done");
        var fresh = window.curatarrSwap.element(await response.text());
        var key = button && button.dataset.key, open = this.querySelector("#picture-upload").open;
        var said = fresh.querySelector("[data-said]").textContent;
        window.curatarrSwap.fill(this, fresh);
        if (open) this.querySelector("#picture-upload").open = true;
        // Read out: a change inside a status that's already on the page.
        var status = this.querySelector("[data-said]");
        status.textContent = "";
        requestAnimationFrame(function () { status.textContent = said; });
        var again = key && this.querySelector('[data-key="' + CSS.escape(key) + '"]');
        (again || this.querySelector("button, summary")).focus({ preventScroll: true });
      } catch (_error) {
        var status = this.querySelector("[data-said]");
        status.textContent = "Curatarr didn't answer. Load the page again to see what changed.";
        if (button) {
          button.classList.remove("is-busy");
          button.removeAttribute("aria-busy");
        }
      }
      this.sending = false;
    }
  }

  if (!customElements.get("title-pictures")) customElements.define("title-pictures", TitlePictures);
})();
