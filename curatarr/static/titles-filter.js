// Library and History: the list follows the filters as they're changed (no
// button, no page reload). The form's data-filters is the id of the list.
// Without script the form still submits.
(function () {
  const form = document.querySelector("form[data-filters]");
  const results = form && document.getElementById(form.dataset.filters);
  if (!results) return;
  form.querySelectorAll(".js-hide").forEach((el) => { el.hidden = true; });
  let timer = null;
  let asked = 0;
  async function refresh() {
    const params = new URLSearchParams(new FormData(form));
    // The page's own path, never form.action: with no action attribute the
    // browser gives the current address, query and all, so after the first
    // keystroke every request carried two queries and was turned down.
    const url = `${location.pathname}?${params}`;
    const mine = ++asked;
    try {
      const response = await fetch(url, { headers: { "X-Requested-With": "fetch" } });
      if (!response.ok || mine !== asked) return;
      const page = window.curatarrSwap.page(await response.text());
      const fresh = page.getElementById(results.id);
      const count = page.querySelector(".page-heading .status-pill");
      if (!fresh || mine !== asked) return;
      window.curatarrSwap.fill(results, fresh);
      const shown = document.querySelector(".page-heading .status-pill");
      if (count && shown) shown.textContent = count.textContent;
      history.replaceState(null, "", url);
    } catch (_error) {
      // offline for a moment: the next keystroke tries again
    }
  }
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(refresh, 250); });
  form.addEventListener("change", () => { clearTimeout(timer); refresh(); });
  form.addEventListener("submit", (event) => { event.preventDefault(); clearTimeout(timer); refresh(); });
})();
