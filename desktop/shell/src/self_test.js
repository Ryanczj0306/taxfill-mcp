// Only with --self-test: goes through the page of the service in place of a person, and changes no data. It sends what it
// finds through an address, like everything else. self_test.rs has the other half, and calls selfTest().
const tell = (found) => {
  location.href = `taxfill-shell:self-test#${encodeURIComponent(JSON.stringify(found))}`;
};
if (location.hostname === "127.0.0.1") {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const until = async (ready) => {
    for (const end = Date.now() + 20000; Date.now() < end; await wait(50)) if (await ready()) return true;
    return false;
  };
  const title = () => document.querySelector("h1")?.textContent;
  const click = (link) => {
    document.body.append(Object.assign(document.createElement("a"), link));
    document.body.lastChild.click();
    document.body.lastChild.remove();
  };
  const saved = [];
  addEventListener("taxfill:saved", (event) => saved.push(event.detail.name));

  const checks = {
    session: async () => {
      if (!(await until(() => title() && !location.hash.startsWith("#t=")))) return false;
      const headers = { "X-TaxFill-Key": sessionStorage.getItem("taxfill_key") };
      return (await fetch("/api/app", { headers })).ok && !(await fetch("/api/app")).ok;
    },
    page: async () => {
      const before = title();
      location.hash = "#/practice";
      return until(() => title() && title() !== before);
    },
    picture: async () => {
      const canvas = Object.assign(document.createElement("canvas"), { width: 4, height: 4 });
      const pen = canvas.getContext("2d");
      pen.fillStyle = "#0b5d57";
      pen.fillRect(0, 0, 4, 4);
      const file = await new Promise((done) => canvas.toBlob(done));
      pen.clearRect(0, 0, 4, 4);
      pen.drawImage(await createImageBitmap(file), 0, 0);
      return Math.abs(pen.getImageData(2, 2, 1, 1).data[1] - 0x5d) < 4;
    },
    download: async () => {
      const file = new Blob(["%PDF-1.4 self-test"], { type: "application/pdf" });
      for (const count of [1, 2]) {
        click({ href: URL.createObjectURL(file), download: "TaxFill self-test.pdf" });
        if (!(await until(() => saved.length === count))) return false;
      }
      click({ href: URL.createObjectURL(file), download: "nowhere.pdf" }); // self_test.rs has no place for it
      if (!(await until(() => saved.length === 3))) return false;
      return saved.join("|") === "TaxFill self-test.pdf|TaxFill self-test 2.pdf|";
    },
    // A request on its way must outlive the print address, and that address must not ask about unsaved input.
    print: async () => {
      let asked = 0;
      const count = () => asked++;
      addEventListener("beforeunload", count);
      const running = fetch("/index.html");
      window.print();
      await wait(100);
      removeEventListener("beforeunload", count);
      return (await running).ok && asked === 0;
    },
    show_file: async () => {
      location.href = "taxfill-shell:show-file";
      await wait(100);
      return true;
    },
    link: async () => {
      click({ href: "https://www.irs.gov/", target: "_blank", rel: "noreferrer noopener" });
      await wait(100);
      return true;
    },
    // Each of these is refused, and this script is still here afterwards.
    stays: async () => {
      const here = location.href;
      for (const url of ["http://localhost:9/", "http://127.0.0.1:9/", "file:///etc/hosts", "data:text/html,x", "about:blank", "taxfill-shell:show-file?/etc/hosts", "tauri://localhost/index.html"]) {
        try {
          location.href = url;
        } catch {} // some are refused by the web view itself
        await wait(100);
      }
      return window.open("http://127.0.0.1:9/") === null && location.href === here;
    },
    no_command: async () => {
      const invoke = window.__TAURI_INTERNALS__?.invoke;
      if (!invoke) return true;
      const calls = [["plugin:webview|print"], ["plugin:event|listen", { event: "x", target: { kind: "Any" }, handler: 1 }], ["plugin:window|title", { label: "main" }]];
      const refused = calls.map(([command, given]) => invoke(command, given).then(() => false, () => true));
      return (await Promise.all(refused)).every(Boolean);
    },
  };

  window.selfTest = async () => {
    const found = { from: "tested" };
    for (const [name, check] of Object.entries(checks)) found[name] = await check().catch(() => false);
    addEventListener("beforeunload", (event) => event.preventDefault()); // as a page with unsaved input does
    tell(found);
  };
  addEventListener("load", async () => {
    await until(title);
    tell({ from: "service", open: Boolean(sessionStorage.getItem("taxfill_key")) });
  });
} else {
  const stopped = () => location.hash === "#stopped" && tell({ from: "stopped" });
  addEventListener("load", stopped);
  addEventListener("hashchange", stopped);
}
