// The first page of the install of everything: the password can be shown, is
// hidden again as it's sent, and the page fits a phone in light and dark.
export default {
  async "the password can be shown, and is sent hidden"({ go, js }) {
    await go("/welcome");
    const type = `document.getElementById("new-password").type`;
    const seen = [await js(type)];
    await js(`document.getElementById("show-password").click()`);
    seen.push(await js(type));
    await js(`(() => { const f = document.querySelector("main form"); f.addEventListener("submit", (e) => e.preventDefault());
      f.username.value = "Alex"; f.password.value = "long enough"; f.requestSubmit(); })()`);
    seen.push(await js(type));
    return seen.join() === "password,text,password" || seen;
  },
  async "it fits a phone"({ go, js, send }) {
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 700, deviceScaleFactor: 1, mobile: true });
      await go("/welcome");
      return await js(`document.documentElement.scrollWidth <= 320 && document.getElementById("show-password").checkVisibility()`);
    } finally {
      await send("Emulation.clearDeviceMetricsOverride");
    }
  },
};
