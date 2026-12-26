// Settings: the list narrows as you type (each setting's name, its page and
// other words for it). Enter opens the first one. Without script the box is a
// plain search.
(function () {
  var form = document.getElementById("settings-find");
  if (!form || new URLSearchParams(location.search).get("q")) return; // already narrowed by the server
  var box = form.querySelector("input");
  form.querySelector(".js-hide").hidden = true;

  function filter() {
    var words = box.value.toLowerCase().split(/\s+/).filter(Boolean), found = 0;
    document.querySelectorAll("[data-settings-page]").forEach(function (page) {
      var here = 0;
      page.querySelectorAll("li").forEach(function (item) {
        var text = (item.textContent + " " + item.dataset.words).toLowerCase() + " " + page.dataset.settingsPage;
        item.hidden = !words.every(function (word) { return text.includes(word); });
        if (!item.hidden) here++;
      });
      page.hidden = !here;
      found += here;
    });
    document.getElementById("settings-none").hidden = found > 0;
    document.getElementById("settings-found").textContent = words.length ? found + " found" : "";
  }
  box.addEventListener("input", filter);
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var first = box.value.trim() && document.querySelector("[data-settings-page]:not([hidden]) li:not([hidden]) a");
    if (first) location.assign(first.href);
  });
  if (box.value) filter(); // kept by the browser going Back
})();
