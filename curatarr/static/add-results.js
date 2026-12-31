// <add-results>: what a search in Library → Add found. Download adds a title
// where it is: only its own controls are replaced, by what happened, so the
// other results, and anything chosen on them, stay. When nothing could be
// added the controls stay too, with why. Without script the page loads again.
(function () {
  class AddResults extends HTMLElement {
    connectedCallback() {
      if (this.started) return;
      this.started = true;
      this.addEventListener("submit", (event) => this.send(event));
    }

    async send(event) {
      var form = event.target, button = form.querySelector("button");
      if (event.defaultPrevented || !form.matches(".add-now")) return;
      event.preventDefault();
      if (form.dataset.sending) return;
      form.dataset.sending = "1";
      button.classList.add("is-busy");
      button.setAttribute("aria-busy", "true");
      var data = new FormData(form), why = "";
      data.set("listed", "part");
      try {
        var response = await fetch(form.action, { method: "POST", body: data });
        var text = await response.text();
        var plain = /^text\/plain/.test(response.headers.get("Content-Type") || "");
        if (response.ok && !response.redirected && !plain) {
          var done = window.curatarrSwap.element(text);
          var focused = form.contains(document.activeElement);
          window.curatarrSwap.replace(form, done, false);
          this.querySelector("[data-said]").textContent = done.textContent.trim();
          if (focused) done.focus({ preventScroll: true });
          return;
        }
        // Its own answers are plain words; anything else is a page.
        if (plain) why = text;
      } catch (_error) { /* said below */ }
      // It may have been added even so: never sent again by itself.
      why = why || "Curatarr didn't answer. Search again to see whether it was added.";
      delete form.dataset.sending;
      button.classList.remove("is-busy");
      button.removeAttribute("aria-busy");
      var error = form.querySelector(".add-error");
      if (!error) {
        error = document.createElement("p");
        error.className = "add-error small text-danger mb-0";
        error.setAttribute("role", "alert");
        form.append(error);
      }
      error.textContent = why;
    }
  }

  if (!customElements.get("add-results")) customElements.define("add-results", AddResults);
})();
