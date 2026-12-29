// <tick-all>: a tick that ticks every box in the <details> it's in, and shows
// a dash when only some are. It's hidden in the page and shows itself, so
// without scripts there's no tick that does nothing. It starts itself wherever
// it's put, a redraw included.
(function () {
  class TickAll extends HTMLElement {
    connectedCallback() {
      this.group = this.closest("details");
      this.tick = this.querySelector("input");
      if (!this.group || !this.tick) return;
      this.hidden = false;
      this.changed = this.changed || this.change.bind(this);
      this.group.addEventListener("change", this.changed);
      this.show();
    }

    disconnectedCallback() {
      if (this.group) this.group.removeEventListener("change", this.changed);
    }

    boxes() {
      return Array.prototype.filter.call(
        this.group.querySelectorAll("input[type=checkbox]"),
        (box) => box !== this.tick,
      );
    }

    change(event) {
      if (event.target === this.tick) {
        this.boxes().forEach((box) => { box.checked = this.tick.checked; });
      }
      this.show();
    }

    show() {
      const boxes = this.boxes();
      const ticked = boxes.filter((box) => box.checked).length;
      this.tick.checked = boxes.length > 0 && ticked === boxes.length;
      this.tick.indeterminate = ticked > 0 && ticked < boxes.length;
    }
  }

  if (!customElements.get("tick-all")) customElements.define("tick-all", TickAll);
})();
