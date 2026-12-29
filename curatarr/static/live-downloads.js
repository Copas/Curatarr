// <live-downloads>: the list of downloads (templates/_downloads.html), which
// fetches itself again every few seconds while the page is looked at. It
// waits while someone is answering "are you sure?" or is on one of its
// buttons, so nothing moves or closes under them.
(function () {
  var INTERVAL_MS = 5000;

  class LiveDownloads extends HTMLElement {
    connectedCallback() { this.later(); }

    disconnectedCallback() {
      clearTimeout(this.timer);
      this.timer = null;
    }

    later() {
      var list = this;
      clearTimeout(this.timer);
      this.timer = this.isConnected ? setTimeout(function () { list.check(); }, INTERVAL_MS) : null;
    }

    busy() {
      return this.contains(document.activeElement) || Boolean(this.querySelector(":popover-open"));
    }

    check() {
      var list = this;
      window.curatarrSwap.visible()
        .then(function () { return list.busy() ? null : fetch(list.dataset.url, { priority: "low" }); })
        .then(function (response) { return response && response.ok && !response.redirected ? response.text() : null; })
        .then(function (html) {
          if (!html || html === list.last || list.busy()) return;
          var next = window.curatarrSwap.page(html).querySelector("live-downloads");
          if (!next) return;
          list.last = html;
          window.curatarrSwap.fill(list, next);
        })
        .catch(function () {})  // Curatarr is restarting, say: try again
        .then(function () { list.later(); });
    }
  }

  if (!customElements.get("live-downloads")) customElements.define("live-downloads", LiveDownloads);
})();
