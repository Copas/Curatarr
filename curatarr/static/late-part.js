// <late-part data-url="…">: a part of a page that has to ask Jellyfin, Radarr
// or Sonarr. The page is shown at once with what Curatarr already knows, and
// this fetches the rest and puts it in place. It starts itself wherever it's
// put. If nothing usable comes back, what's shown stays and its waiting note
// (.late-note) says so.
(function () {
  class LatePart extends HTMLElement {
    connectedCallback() {
      if (this.started || !this.dataset.url) return;
      this.started = true;
      var part = this;
      part.setAttribute("aria-busy", "true");
      fetch(part.dataset.url, { headers: { Accept: "text/html" } })
        .then(function (response) {
          // Signed out meanwhile: the answer is the sign-in page, not this part.
          if (!response.ok || response.redirected) throw new Error(response.status);
          return response.text();
        })
        .then(function (html) {
          var fresh = window.curatarrSwap.page(html).querySelector("[data-late]");
          if (!fresh) throw new Error("nothing usable");
          window.curatarrSwap.fill(part, fresh);
        })
        .catch(function () {
          var note = part.querySelector(".late-note");
          if (note) note.textContent = "Couldn't load the rest just now. Reload the page to try again.";
        })
        .then(function () { part.removeAttribute("aria-busy"); });
    }
  }

  if (!customElements.get("late-part")) customElements.define("late-part", LatePart);
})();
