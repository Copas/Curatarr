// <space-map data-url="…">: a map of what fills a disk. Every block's area is
// what it takes; its colour is its "tone". It draws any tree of
// { label, size, children | tone + note, id } with a "tones" list for the
// legend, and knows nothing else about what's in it:
//   - a block with children opens, and the trail above leads back (so does
//     the browser's Back);
//   - a block with an id shows its card, fetched from data-card-url + id; a
//     button in the card with data-map-seasons opens data-seasons-url + id;
//   - what's too small to draw is one strip at the bottom that opens too.
// One Tab stop: the arrow keys go from block to block, Escape goes back out.
(function () {
  var HEAD = 24;      // a group's name, and the strip for what's too small
  var GROUPED = 560;  // narrower than this, one group at a time
  var TOLERANCE = 3;

  function size(bytes) {
    var units = ["MB", "GB", "TB"], n = 0;
    bytes /= 1048576;
    while (bytes >= 1024 && n < 2) { bytes /= 1024; n++; }
    return bytes.toFixed([0, 1, 2][n]) + " " + units[n];
  }

  // Rectangles for sizes (largest first) filling a box, each as near square
  // as it gets: rows along the shorter side, closed when one more would make
  // them thinner (Bruls, Huizing and van Wijk's "squarified" treemap).
  function squarify(sizes, box) {
    var left = sizes.reduce(function (a, b) { return a + b; }, 0), out = [], i = 0;
    var x = box.x, y = box.y, w = box.w, h = box.h;
    while (i < sizes.length && left > 0) {
      var side = Math.min(w, h), scale = (w * h) / left, sum = 0, worst = Infinity, n = i;
      while (n < sizes.length) {
        var next = sum + sizes[n] * scale;
        var ratio = Math.max((side * side * sizes[i] * scale) / (next * next), (next * next) / (side * side * sizes[n] * scale));
        if (ratio > worst) break;
        worst = ratio; sum = next; n++;
      }
      var deep = sum / side, at = 0;
      for (; i < n; i++) {
        var long = (sizes[i] * scale) / deep;
        out.push(w >= h ? { x: x, y: y + at, w: deep, h: long } : { x: x + at, y: y, w: long, h: deep });
        at += long;
        left -= sizes[i];
      }
      if (w >= h) { x += deep; w -= deep; } else { y += deep; h -= deep; }
    }
    return out;
  }

  // How many of these (largest first) can be drawn in an area with none
  // smaller than `least`.
  function fits(nodes, area, least) {
    var sum = 0, n = 0;
    while (n < nodes.length) {
      sum += nodes[n].size;
      if (n && (nodes[n].size / sum) * area < least) break;
      n++;
    }
    return n;
  }

  function el(tag, name, text) {
    var made = document.createElement(tag);
    if (name) made.className = name;
    if (text !== undefined) made.textContent = text;
    return made;
  }

  class SpaceMap extends HTMLElement {
    connectedCallback() {
      if (this.started) return;
      this.started = true;
      this.stage = this.querySelector(".map-stage");
      this.card = this.querySelector(".map-card");
      this.opened = {};  // trees fetched for a title, by id
      this.blocks = [];
      this.path = [];
      this.stage.addEventListener("click", (event) => {
        var block = event.target.closest(".map-block");
        if (block) this.press(this.blocks[block.dataset.n]);
      });
      this.stage.addEventListener("keydown", (event) => this.key(event));
      this.addEventListener("click", (event) => {
        var seasons = event.target.closest("[data-map-seasons]");
        if (seasons) this.go([...this.path, "t" + seasons.dataset.mapSeasons], true);
        else if (event.target.closest("[data-map-close]")) this.close(true);
      });
      this.popped = (event) => this.go((event.state && event.state.map) || this.home, false);
      this.load();
    }

    disconnectedCallback() {
      window.removeEventListener("popstate", this.popped);
      if (this.watcher) this.watcher.disconnect();
    }

    async load() {
      try {
        this.tree = await this.fetch(this.dataset.url);
      } catch (_error) {
        this.stage.querySelector(".map-note").textContent = "Couldn't draw the map just now. Reload the page to try again.";
        return;
      }
      if (!this.isConnected) return;
      if (!this.tree.children.length) {
        this.stage.querySelector(".map-note").textContent = "Nothing here takes any space.";
        return;
      }
      var grouped = this.tree.children.some(function (node) { return node.children; });
      this.home = grouped && this.stage.clientWidth < GROUPED ? [0] : [];
      window.addEventListener("popstate", this.popped);
      await this.go((history.state && history.state.map) || this.home, false);
      var width = this.stage.clientWidth, height = this.stage.clientHeight;
      this.watcher = new ResizeObserver(() => {
        // A phone's bars coming and going change the height a little.
        if (Math.abs(this.stage.clientWidth - width) < 2 && Math.abs(this.stage.clientHeight - height) < 120) return;
        width = this.stage.clientWidth;
        height = this.stage.clientHeight;
        requestAnimationFrame(() => this.draw());
      });
      this.watcher.observe(this.stage);
    }

    async fetch(url) {
      var response = await fetch(url, { headers: { Accept: "application/json" } });
      if (!response.ok || response.redirected) throw new Error(response.status);
      return response.json();
    }

    // The nodes along a path: a number is a child, "s12" the children from
    // the twelfth on (too small to draw), "t<id>" a title's own tree.
    async trail(path) {
      var node = this.tree, found = [node];
      for (var step of path) {
        if (typeof step === "number") node = node.children[step];
        else if (step[0] === "s") {
          var rest = node.children.slice(Number(step.slice(1)));
          node = { label: "Smaller ones", children: rest, size: rest.reduce(function (a, b) { return a + b.size; }, 0) };
        } else {
          var id = step.slice(1);
          this.opened[id] = this.opened[id] || await this.fetch(this.dataset.seasonsUrl + encodeURIComponent(id));
          node = this.opened[id];
        }
        if (!node || !node.children || !node.children.length) return null;
        found.push(node);
      }
      return found;
    }

    async go(path, push) {
      var mine = this.asked = (this.asked || 0) + 1, inside = this.contains(document.activeElement);
      var trail = null;
      try { trail = await this.trail(path); } catch (_error) { this.say("Curatarr didn't answer. Try again in a moment."); return; }
      if (mine !== this.asked || !this.isConnected) return;
      if (!trail) { if (push) return; path = []; trail = [this.tree]; }
      this.close(false);
      this.path = path;
      this.nodes = trail;
      if (push) history.pushState({ map: path }, "", location.href);
      this.draw();
      this.say(trail[trail.length - 1].label + ", " + size(trail[trail.length - 1].size));
      if (inside && push) this.focusOn(0);
    }

    say(text) { this.querySelector(".map-said").textContent = text; }

    draw() {
      var stage = this.stage, node = this.nodes[this.nodes.length - 1];
      var box = { x: 0, y: 0, w: stage.clientWidth, h: stage.clientHeight };
      if (!box.w || !box.h) return;
      var held = stage.contains(document.activeElement) ? Number(document.activeElement.dataset.n) : -1;
      var coarse = matchMedia("(pointer: coarse)").matches;
      this.blocks = [];
      var content = document.createDocumentFragment();
      var groups = node.children.some(function (child) { return child.children; });
      if (groups && box.w >= GROUPED) {
        var rects = squarify(node.children.map(function (child) { return child.size; }), box);
        node.children.forEach((child, n) => {
          var r = rects[n], path = [...this.path, n];
          if (r.w < 90 || r.h < 70) { this.block(content, r, child, { path: path }); return; }
          var group = el("div");
          group.setAttribute("role", "group");
          group.setAttribute("aria-label", child.label);
          this.block(group, { x: r.x, y: r.y, w: r.w, h: HEAD }, child, { path: path, name: "map-head" });
          this.fill(group, { x: r.x, y: r.y + HEAD, w: r.w, h: r.h - HEAD }, child.children, path, coarse ? 576 : 150);
          content.appendChild(group);
        });
      } else this.fill(content, box, node.children, this.path, coarse ? 900 : 400);
      stage.setAttribute("role", "listbox");
      stage.replaceChildren(content);
      if (this.blocks[0]) this.blocks[0].el.tabIndex = 0;
      if (held >= 0) this.focusOn(Math.min(held, this.blocks.length - 1));
      this.crumbs();
      this.legend(this.nodes.slice().reverse().find(function (n) { return n.tones; }));
    }

    fill(parent, box, nodes, path, least) {
      var count = fits(nodes, box.w * box.h, least), rest = nodes.length - count;
      if (rest) {
        count = fits(nodes, box.w * (box.h - HEAD), least);
        rest = nodes.length - count;
      }
      var shown = nodes.slice(0, count);
      var rects = squarify(shown.map(function (n) { return n.size; }), { x: box.x, y: box.y, w: box.w, h: box.h - (rest ? HEAD : 0) });
      shown.forEach((node, n) => this.block(parent, rects[n], node, node.children ? { path: [...path, n] } : {}));
      if (!rest) return;
      var sum = nodes.slice(count).reduce(function (a, b) { return a + b.size; }, 0);
      this.block(parent, { x: box.x, y: box.y + box.h - HEAD, w: box.w, h: HEAD },
        { label: rest + " smaller", size: sum }, { path: [...path, "s" + count], name: "map-rest" });
    }

    block(parent, r, node, more) {
      var made = el("button", "map-block" + (more.name ? " " + more.name : node.tone ? " map-tone-" + node.tone : ""));
      made.type = "button";
      made.tabIndex = -1;
      made.dataset.n = this.blocks.length;
      made.setAttribute("role", "option");
      made.setAttribute("aria-selected", String(!!node.id && node.id === this.picked));
      made.style.left = r.x + "px";
      made.style.top = r.y + "px";
      made.style.width = Math.max(r.w - 1.5, 1) + "px";
      made.style.height = Math.max(r.h - 1.5, 1) + "px";
      var words = node.label + ", " + size(node.size) + (node.note ? ", " + node.note : "");
      made.setAttribute("aria-label", words + (more.path ? ", opens" : ""));
      made.title = words;
      if (more.name) made.append(el("span", "", node.label + " · " + size(node.size) + (more.name === "map-rest" ? " ›" : "")));
      else if (r.w > 46 && r.h > 24) {
        if (r.w > 190 && r.h > 110) made.classList.add("is-big");
        made.append(el("span", "", node.label));
        if (r.h > 44) made.append(el("span", "", size(node.size)));
        if (r.h > 62 && r.w > 110 && node.note) made.append(el("span", "", node.note));
      }
      parent.appendChild(made);
      this.blocks.push({ el: made, node: node, path: more.path });
    }

    crumbs() {
      var nav = this.querySelector(".map-crumbs"), last = this.nodes.length - 1;
      nav.replaceChildren();
      this.nodes.forEach((node, n) => {
        if (n) { var arrow = el("span", "", "›"); arrow.setAttribute("aria-hidden", "true"); nav.append(arrow); }
        if (n === last) { var here = el("span", "", node.label + " · " + size(node.size)); here.setAttribute("aria-current", "true"); nav.append(here); return; }
        var back = el("button", "", node.label);
        back.type = "button";
        back.addEventListener("click", () => this.go(this.path.slice(0, n), true));
        nav.append(back);
      });
    }

    legend(node) {
      this.querySelector(".map-legend").replaceChildren(...node.tones.map(function (tone) {
        var row = el("span"), key = el("i", "map-tone-" + tone.key);
        row.append(key, tone.label + " · " + size(tone.size));
        return row;
      }));
    }

    press(block) {
      if (block.path) this.go(block.path, true);
      else if (block.node.id) this.pick(block);
      else this.say(block.el.title);
      this.rove(block.el);
    }

    async pick(block) {
      var id = block.node.id;
      this.picked = id;
      this.blocks.forEach(function (b) { b.el.setAttribute("aria-selected", String(b.node.id === id)); });
      this.say(block.el.title);
      try {
        var response = await fetch(this.dataset.cardUrl + encodeURIComponent(id), { headers: { Accept: "text/html" } });
        if (!response.ok || response.redirected) throw new Error(response.status);
        var fresh = window.curatarrSwap.page(await response.text()).querySelector("[data-title]");
        if (!fresh) throw new Error("nothing usable");
        if (this.picked !== id) return;
        this.card.replaceChildren(document.adoptNode(fresh));
        this.card.hidden = false;
      } catch (_error) {
        if (this.picked === id) this.say("Couldn't open " + block.node.label + ". Try again in a moment.");
      }
    }

    close(back) {
      var id = this.picked;
      this.picked = null;
      this.card.hidden = true;
      this.card.replaceChildren();
      this.blocks.forEach(function (b) { b.el.setAttribute("aria-selected", "false"); });
      var was = back && this.blocks.findIndex(function (b) { return b.node.id === id; });
      if (back) this.focusOn(Math.max(was, 0));
    }

    rove(to) {
      this.blocks.forEach(function (b) { b.el.tabIndex = b.el === to ? 0 : -1; });
    }

    focusOn(n) {
      if (!this.blocks[n]) return;
      this.rove(this.blocks[n].el);
      this.blocks[n].el.focus({ preventScroll: true });
    }

    key(event) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      if (event.key === "Escape") {
        if (!this.card.hidden) this.close(true);
        else if (this.path.length) this.go(this.path.slice(0, -1), true);
        else return;
        event.preventDefault();
        return;
      }
      var side = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" }[event.key];
      var to = side && this.nearest(event.target, side);
      if (!to) return;  // at the edge, the page scrolls as usual
      event.preventDefault();
      this.rove(to);
      to.focus({ preventScroll: true });
      to.scrollIntoView({ block: "nearest", inline: "nearest" });
    }

    // The next block that way: one beside this one first, else the closest.
    nearest(from, side) {
      var a = from.getBoundingClientRect(), flat = side === "left" || side === "right";
      var best = null, least = Infinity;
      this.blocks.forEach(function (block) {
        if (block.el === from) return;
        var b = block.el.getBoundingClientRect();
        var gap = { left: a.left - b.right, right: b.left - a.right, up: a.top - b.bottom, down: b.top - a.bottom }[side];
        if (gap < -TOLERANCE) return;
        var beside = flat ? b.top < a.bottom - 1 && b.bottom > a.top + 1 : b.left < a.right - 1 && b.right > a.left + 1;
        var off = flat ? Math.abs(b.top + b.bottom - a.top - a.bottom) / 2 : Math.abs(b.left + b.right - a.left - a.right) / 2;
        var score = beside ? Math.round(Math.max(gap, 0)) + off / 1e5 : 1e6 + gap + 2 * off;
        if (score < least) { least = score; best = block.el; }
      });
      return best;
    }
  }

  if (!customElements.get("space-map")) customElements.define("space-map", SpaceMap);
})();
