//! `--self-test <folder>`: the whole way without a person, a window or a Dock icon. Files go into the folder, nothing is
//! printed or opened, and `result.json` says what worked. The program ends with 0 when all of it did, else with 1.
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicUsize, Ordering::SeqCst};
use std::sync::mpsc::{self, Receiver, Sender};
use std::thread;
use std::time::{Duration, Instant};

use serde_json::{Map, Value, json};
use tauri::{AppHandle, Url};

use crate::service::Service;
use crate::{ask_page, chosen, lock, shell, window, words};

pub const SCRIPT: &str = include_str!("self_test.js");
const LONGEST: Duration = Duration::from_secs(150);
const FILE: &str = "TaxFill self-test.pdf";
const SECOND: &str = "TaxFill self-test 2.pdf";

type Found = Map<String, Value>;

pub struct SelfTest {
    folder: PathBuf,
    /// What a person would have got: a file opened, a page printed, a dialog.
    seen: Mutex<Vec<String>>,
    refused: AtomicUsize,
    /// How often the question about unsaved input came.
    asked: AtomicUsize,
    /// What self_test.js sends.
    page: (Mutex<Sender<Found>>, Mutex<Receiver<Found>>),
    written: AtomicBool,
    /// 1 until every check has passed.
    pub code: AtomicI32,
}

/// None: not a self-test. The folder must be there or can be made.
pub fn from_arguments() -> Option<std::io::Result<SelfTest>> {
    let mut given = std::env::args_os().skip(1);
    (given.next()? == "--self-test").then(|| {
        let folder = std::path::absolute(PathBuf::from(given.next().unwrap_or_default()))?;
        std::fs::create_dir_all(&folder)?;
        let (send, receive) = mpsc::channel();
        Ok(SelfTest {
            folder,
            seen: Mutex::default(),
            refused: AtomicUsize::new(0),
            asked: AtomicUsize::new(0),
            page: (Mutex::new(send), Mutex::new(receive)),
            written: AtomicBool::new(false),
            code: AtomicI32::new(1),
        })
    })
}

impl SelfTest {
    pub fn note(&self, what: String) {
        lock(&self.seen).push(what);
    }

    /// An address that the page asked for and did not get. Those of the script are its way to say something.
    pub fn refused(&self, url: &Url) {
        if url.scheme() == "taxfill-shell" && url.path() == "self-test" {
            let said = percent_encoding::percent_decode_str(url.fragment().unwrap_or_default()).decode_utf8_lossy();
            let _ = lock(&self.page.0).send(serde_json::from_str(&said).unwrap_or_default());
        } else {
            self.refused.fetch_add(1, SeqCst);
        }
    }

    /// In place of the Downloads folder one that is not there yet; and for one file a place where no folder can be made.
    pub fn downloads(&self, asked: &Path) -> PathBuf {
        let folder = self.folder.join("Downloads");
        if asked.to_string_lossy().contains("nowhere") { folder.join(FILE) } else { folder }
    }

    /// In place of a person who is asked whether to go on without saving: no.
    pub fn goes_on(&self) -> bool {
        self.asked.fetch_add(1, SeqCst);
        false
    }

    /// What the script says next, which must come from this page.
    fn next(&self, page: &str) -> Result<Found, &'static str> {
        let said = lock(&self.page.1).recv().map_err(|_| "the page is gone")?;
        match said.get("from").and_then(Value::as_str) {
            Some(name) if name == page => Ok(said),
            Some("stopped") => Err("the service stopped, or did not start"),
            _ => Err("the page is not where it should be"),
        }
    }

    /// Whether this way to leave asks once, and leaves everything as it is after a no.
    fn asks(&self, app: &AppHandle, leave: impl FnOnce()) -> bool {
        let before = self.asked.load(SeqCst);
        leave();
        let once = || self.asked.load(SeqCst) == before + 1 && !shell(app).asking.load(SeqCst);
        until(once) && {
            thread::sleep(Duration::from_millis(200)); // the answer goes its way, and no second question comes
            once() && window(app).is_some()
        }
    }
}

fn until(ready: impl Fn() -> bool) -> bool {
    let begun = Instant::now();
    while !ready() {
        if begun.elapsed() > Duration::from_secs(8) {
            return false;
        }
        thread::sleep(Duration::from_millis(20));
    }
    true
}

/// As a click in the menu, which comes on the main thread.
fn choose(app: &AppHandle, item: &'static str) {
    let to = app.clone();
    let _ = app.run_on_main_thread(move || chosen(&to, item));
}

pub fn run(app: &AppHandle) {
    let late = app.clone();
    thread::spawn(move || {
        thread::sleep(LONGEST);
        end(&late, Err("it took too long"));
        std::process::exit(1); // also when there was a result and the program did not end
    });
    let app = app.clone();
    thread::spawn(move || {
        if let Some(test) = &shell(&app).test {
            end(&app, go_through(&app, test));
        }
    });
}

/// Writes the result, unless there is one, and ends the program.
fn end(app: &AppHandle, found: Result<Found, &'static str>) {
    let Some(test) = &shell(app).test else { return };
    if test.written.swap(true, SeqCst) {
        return;
    }
    let ok = found.as_ref().is_ok_and(|found| found.values().all(|passed| *passed == Value::Bool(true)));
    let result = match found {
        Ok(found) => json!({ "ok": ok, "checks": found }),
        Err(why) => json!({ "ok": false, "error": why }),
    };
    let _ = std::fs::write(test.folder.join("result.json"), format!("{result:#}\n"));
    if !ok {
        crate::stop(app);
        std::process::exit(1);
    }
    test.code.store(0, SeqCst);
    // The page is new and holds nothing, so nobody is asked: the end that a logout takes too.
    #[cfg(target_os = "macos")]
    crate::mac::terminate();
    #[cfg(not(target_os = "macos"))]
    crate::quit(app);
}

fn go_through(app: &AppHandle, test: &SelfTest) -> Result<Found, &'static str> {
    let shell = shell(app);
    test.next("service")?;
    let run = |script: &str| drop(window(app).map(|window| window.eval(script)));
    run("selfTest()");
    let mut found = test.next("tested")?;
    found.remove("from");
    let mut check = |name: &str, passed: bool| drop(found.insert(name.to_owned(), passed.into()));

    // What the page asked for, with the commands that would have run.
    let folder = test.folder.join("Downloads");
    let whole = |name| std::fs::read(folder.join(name)).is_ok_and(|bytes| bytes == b"%PDF-1.4 self-test");
    let shown = format!("open -R {}", folder.join(SECOND).display());
    let expected = ["dialog: not saved", "print", &shown, "open https://www.irs.gov/"];
    check("files_whole", whole(FILE) && whole(SECOND));
    check("caught", *lock(&test.seen) == expected);
    check("refused", test.refused.load(SeqCst) >= 4);

    // The menu.
    let width = || ask_page(app, "main", "innerWidth").ok().and_then(|width| width.parse::<f64>().ok()).unwrap_or_default();
    let usual = width();
    choose(app, "zoom_in");
    let larger = until(|| (1.0..usual - 1.0).contains(&width()));
    choose(app, "actual_size");
    let as_before = until(|| width() == usual);
    choose(app, "zoom_out");
    check("zoom", larger && as_before && until(|| width() > usual + 1.0));
    choose(app, "print");
    check("menu_print", until(|| lock(&test.seen).iter().filter(|what| *what == "print").count() == 2));
    choose(app, "guide");
    let place = words::say("TaxFill guide\"", "TaxFill guide#en\""); // the end of the title, and the part it opens at
    check("guide", until(|| ask_page(app, "guide", "document.title + location.hash").is_ok_and(|said| said.ends_with(place))));

    // Every way to leave a page with unsaved input.
    check("asks_on_reload", test.asks(app, || choose(app, "reload")));
    check("asks_on_quit", test.asks(app, || choose(app, "quit")));
    check("asks_on_close", test.asks(app, || drop(window(app).map(|window| window.close()))));
    #[cfg(target_os = "macos")]
    check("asks_in_the_dock_and_at_logout", test.asks(app, crate::mac::terminate));

    // The service is killed, the page says so, and "Start again" does what it says.
    let port = *lock(&shell.port);
    let _ = lock(&shell.service).as_mut().map(Service::kill);
    test.next("stopped")?;
    let links = "(() => { const all = [...document.querySelectorAll('#stopped a')]; all.at(-1).click(); return all.length === 2 && all.every((a) => a.href === 'taxfill-shell:start'); })()";
    check("both_links_start_again", ask_page(app, "main", links).is_ok_and(|said| said == "true"));
    let again = test.next("service")?;
    let new_port = *lock(&shell.port);
    check("started_again", again.get("open") == Some(&true.into()) && new_port.is_some() && new_port != port);
    Ok(found)
}
