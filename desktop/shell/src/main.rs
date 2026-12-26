//! The TaxFill window. It starts the service (`taxfill web`, service.rs), shows its page, and stops it at the end.
//! The page can call nothing in here: what it needs goes through addresses that are caught (address.rs).
//! The address of the service holds a token that is good for one sign-in. It must not get into a log or an argument.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod address;
mod files;
#[cfg(target_os = "macos")]
mod mac;
mod one;
mod self_test;
mod service;
mod words;

use std::ffi::OsStr;
use std::io::{self, BufReader};
use std::path::{Path, PathBuf};
use std::process::{ChildStdout, Command};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::SeqCst};
use std::sync::mpsc::{self, RecvTimeoutError, Sender};
use std::sync::{Mutex, MutexGuard, OnceLock, PoisonError};
use std::thread;
use std::time::Duration;

use tauri::webview::{DownloadEvent, PageLoadEvent};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent, Wry};

use address::{Act, act};
use self_test::SelfTest;
use service::Service;

const START_WITHIN: Duration = Duration::from_secs(60);
const PYTHON: &str = if cfg!(windows) { "python/python.exe" } else { "python/bin/python3" };
/// The sizes of the page; the second is the one it opens with.
const SIZES: [f64; 8] = [0.85, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0, 2.5];
const ACTUAL_SIZE: usize = 1;

pub struct Shell {
    service: Mutex<Option<Service>>,
    /// From the start of the service until its end has been shown.
    running: AtomicBool,
    /// Dropped when the page of the service is there; until then the time to start runs.
    starting: Mutex<Option<Sender<()>>>,
    /// The port of the service while its page is shown.
    port: Mutex<Option<u16>>,
    /// The files on their way, by their address, and the last one that arrived.
    saving: Mutex<Vec<(Url, PathBuf)>>,
    saved: Mutex<Option<PathBuf>>,
    asking: AtomicBool,
    /// Which of SIZES both windows have.
    size: AtomicUsize,
    test: Option<SelfTest>,
}

static APP: OnceLock<AppHandle> = OnceLock::new();

fn shell(app: &AppHandle) -> &Shell {
    app.state::<Shell>().inner()
}

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

fn window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

fn main() {
    let test = match self_test::from_arguments() {
        Some(Err(why)) => {
            eprintln!("--self-test needs a folder: {why}");
            std::process::exit(2);
        }
        given => given.and_then(Result::ok),
    };
    let context = tauri::generate_context!();
    let folder = dirs::cache_dir().unwrap_or_else(std::env::temp_dir).join(&context.config().identifier);
    let Some(_open) = one::only_one(&folder, || if let Some(app) = APP.get() { to_front(app) }) else {
        std::process::exit(if test.is_some() { 1 } else { 0 });
    };
    tauri::Builder::default()
        .activate_ignoring_other_apps(test.is_none())
        .manage(Shell {
            service: Mutex::default(),
            running: AtomicBool::default(),
            starting: Mutex::default(),
            port: Mutex::default(),
            saving: Mutex::default(),
            saved: Mutex::default(),
            asking: AtomicBool::default(),
            size: AtomicUsize::new(ACTUAL_SIZE),
            test,
        })
        .menu(words::menu)
        .on_menu_event(|app, event| chosen(app, event.id().as_ref()))
        .setup(|app| {
            let app = app.handle();
            let _ = APP.set(app.clone());
            open_window(app)?;
            #[cfg(target_os = "macos")]
            mac::ask_before_quit();
            start(app);
            if shell(app).test.is_some() {
                self_test::run(app);
            }
            Ok(())
        })
        .build(context)
        .expect("the window system did not start")
        .run(|app, event| match event {
            RunEvent::Exit => {
                stop(app);
                if let Some(test) = &shell(app).test {
                    std::process::exit(test.code.load(SeqCst));
                }
            }
            #[cfg(target_os = "macos")]
            RunEvent::Reopen { .. } => to_front(app),
            _ => {}
        });
}

// ── The window ──────────────────────────────────────────────────────────────

/// An item of the menu that is our own.
fn chosen(app: &AppHandle, item: &str) {
    match item {
        "quit" => quit(app),
        "reload" => reload(app),
        "guide" => drop(open_guide(app)),
        "print" => print(app, front(app)),
        "actual_size" => resize(app, |_| ACTUAL_SIZE),
        "zoom_in" => resize(app, |size| (size + 1).min(SIZES.len() - 1)),
        "zoom_out" => resize(app, |size| size.saturating_sub(1)),
        _ => {}
    }
}

/// What both windows have in common. Without `disable_drag_drop_handler` a file or text that is dropped on the page is swallowed.
fn new_window<'a>(app: &'a AppHandle, label: &str, page: &str) -> WebviewWindowBuilder<'a, Wry, AppHandle> {
    let shown = shell(app).test.is_none();
    WebviewWindowBuilder::new(app, label, WebviewUrl::App(page.into()))
        .visible(shown)
        .focused(shown)
        .incognito(true) // cookies and the rest stay in memory
        .disable_drag_drop_handler()
}

fn open_window(app: &AppHandle) -> tauri::Result<()> {
    let test = shell(app).test.as_ref();
    #[cfg(target_os = "macos")]
    if test.is_some() {
        app.set_activation_policy(tauri::ActivationPolicy::Accessory)?; // no Dock icon
    }
    let script = [include_str!("start.js"), if test.is_some() { self_test::SCRIPT } else { "" }].concat();
    let (loads, closes, downloads) = (app.clone(), app.clone(), app.clone());
    let window = new_window(app, "main", "index.html")
        .title("TaxFill")
        .inner_size(1200.0, 820.0)
        .min_inner_size(400.0, 400.0)
        .initialization_script(script)
        .on_navigation(move |url| may_load(&loads, url))
        .on_page_load(|window, page| {
            // Not "Finished": that of our own page can already carry the next address.
            if page.event() == PageLoadEvent::Started && !address::is_own_page(page.url()) {
                lock(&shell(window.app_handle()).starting).take();
            }
        })
        .on_download(move |_, event| download(&downloads, event))
        .build()?;
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            api.prevent_close();
            quit(&closes);
        }
    });
    Ok(())
}

fn open_guide(app: &AppHandle) -> tauri::Result<()> {
    if let Some(guide) = app.get_webview_window("guide") {
        return guide.set_focus();
    }
    let links = app.clone();
    let guide = new_window(app, "guide", words::say("guide.html", "guide.html#en"))
        .title(words::say("TaxFill 使用说明", "TaxFill Guide"))
        .inner_size(720.0, 760.0)
        .on_navigation(move |url| match act(url, None) {
            Act::Browser => {
                open(&links, &[url.as_str().as_ref()]);
                false
            }
            other => other == Act::Load,
        })
        .build()?;
    guide.set_zoom(SIZES[shell(app).size.load(SeqCst)])
}

fn front(app: &AppHandle) -> Option<WebviewWindow> {
    app.webview_windows().into_values().find(|window| window.is_focused().unwrap_or(false)).or_else(|| window(app))
}

fn resize(app: &AppHandle, to: impl Fn(usize) -> usize) {
    let size = &shell(app).size;
    size.store(to(size.load(SeqCst)), SeqCst);
    for window in app.webview_windows().values() {
        let _ = window.set_zoom(SIZES[size.load(SeqCst)]);
    }
}

fn to_front(app: &AppHandle) {
    if let (Some(window), None) = (window(app), &shell(app).test) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// One of our own two pages: "Starting", or with "#stopped" the one that says so.
fn show_own_page(app: &AppHandle, part: Option<&str>) {
    let address = if cfg!(windows) { "http://tauri.localhost/index.html" } else { "tauri://localhost/index.html" };
    if let (Some(window), Ok(mut url)) = (window(app), Url::parse(address)) {
        url.set_fragment(part);
        let _ = window.navigate(url);
    }
}

// ── The service ─────────────────────────────────────────────────────────────

fn start(app: &AppHandle) {
    if shell(app).running.swap(true, SeqCst) {
        return;
    }
    let app = app.clone();
    thread::spawn(move || {
        let shell = shell(&app);
        if let Ok(folder) = app.path().resource_dir()
            && let Ok((service, out)) = Service::start(&folder.join(PYTHON))
        {
            *lock(&shell.service) = Some(service);
            follow(&app, out); // until the service closes its stdout, which it does when it ends
            stop(&app);
        }
        *lock(&shell.port) = None;
        lock(&shell.starting).take();
        shell.running.store(false, SeqCst);
        show_own_page(&app, Some("stopped"));
    });
}

fn follow(app: &AppHandle, out: ChildStdout) {
    let shell = shell(app);
    let late = app.clone();
    *lock(&shell.starting) = Some(limit(START_WITHIN, move || stop(&late)));
    let mut out = BufReader::new(out);
    if let (Some(url), Some(window)) = (service::read_address(&mut out), window(app)) {
        *lock(&shell.port) = url.port();
        let _ = window.navigate(url);
    }
    let _ = io::copy(&mut out, &mut io::sink()); // a service whose output nobody reads would stand still
}

/// Runs `late` after this time, unless what this returns is dropped before.
fn limit(time: Duration, late: impl FnOnce() + Send + 'static) -> Sender<()> {
    let (there, dropped) = mpsc::channel();
    thread::spawn(move || {
        if dropped.recv_timeout(time) == Err(RecvTimeoutError::Timeout) {
            late();
        }
    });
    there
}

fn stop(app: &AppHandle) {
    if let Some(service) = lock(&shell(app).service).as_mut() {
        service.stop();
    }
}

// ── What the page asks for ──────────────────────────────────────────────────

fn may_load(app: &AppHandle, url: &Url) -> bool {
    let shell = shell(app);
    // Not in the match: what is done there takes the lock of `port` too.
    let act = act(url, *lock(&shell.port));
    match act {
        Act::Load => return true,
        Act::Browser => open(app, &[url.as_str().as_ref()]),
        Act::ShowFile => show_file(app, lock(&shell.saved).as_deref()),
        Act::Print => print(app, window(app)),
        Act::Start => {
            show_own_page(app, None);
            start(app);
        }
        Act::Refuse => {
            if let Some(test) = &shell.test {
                test.refused(url);
            }
        }
    }
    false
}

fn print(app: &AppHandle, window: Option<WebviewWindow>) {
    if let Some(test) = &shell(app).test {
        return test.note("print".into());
    }
    // Afterwards, and not from inside the answer that the web view waits for.
    thread::spawn(move || window.map(|window| window.print()));
}

/// The system's own way to open something; no text of the page other than an https address or our own file name gets here.
fn open(app: &AppHandle, what: &[&OsStr]) {
    if let Some(test) = &shell(app).test {
        return test.note(format!("open {}", what.join(OsStr::new(" ")).to_string_lossy()));
    }
    let mut command = if cfg!(windows) { Command::new("explorer.exe") } else { Command::new("/usr/bin/open") };
    if let Ok(mut child) = command.args(what).spawn() {
        thread::spawn(move || child.wait());
    }
}

/// The file in its folder, or only the folder when the file has been moved away.
fn show_file(app: &AppHandle, file: Option<&Path>) {
    let Some(file) = file else { return };
    match file.parent() {
        Some(folder) if !file.exists() => open(app, &[folder.as_os_str()]),
        _ if cfg!(windows) => open(app, &["/select,".as_ref(), file.as_os_str()]),
        _ => open(app, &["-R".as_ref(), file.as_os_str()]),
    }
}

/// Into Downloads, and never over a file that is there.
fn download(app: &AppHandle, event: DownloadEvent<'_>) -> bool {
    let shell = shell(app);
    match event {
        DownloadEvent::Requested { url, destination } => {
            let ours = lock(&shell.port).is_some_and(|port| address::is_file_of_service(&url, port));
            let downloads = dirs::download_dir();
            let test = shell.test.as_ref().map(|test| test.downloads(destination));
            let Some(folder) = test.or(downloads.clone()).filter(|_| ours) else {
                return false;
            };
            let _ = std::fs::create_dir_all(&folder); // a person can have removed it
            let mut saving = lock(&shell.saving);
            let on_their_way: Vec<_> = saving.iter().map(|(_, path)| path.clone()).collect();
            let is_taken = |name: &str| downloads.is_some_and(|folder| folder.join(name).exists());
            *destination = files::place(&folder, destination, is_taken, &on_their_way);
            saving.push((url, destination.clone()));
        }
        DownloadEvent::Finished { url, success, .. } => {
            let mut saving = lock(&shell.saving);
            let Some(at) = saving.iter().position(|(from, _)| *from == url) else { return true };
            let (_, path) = saving.remove(at);
            let Some(window) = window(app) else { return true };
            // No name: it was not saved, and the page must not go on saying that it is on its way.
            let name = path.file_name().filter(|_| success).unwrap_or_default().to_string_lossy();
            let detail = serde_json::json!({ "detail": { "name": name } });
            let _ = window.eval(format!("dispatchEvent(new CustomEvent('taxfill:saved', {detail}))"));
            if success {
                *lock(&shell.saved) = Some(path);
            } else if let Some(test) = &shell.test {
                test.note("dialog: not saved".into());
            } else {
                thread::spawn(move || words::not_saved(&window));
            }
        }
        _ => {}
    }
    true
}

// ── Leaving ─────────────────────────────────────────────────────────────────

/// Whether the page would hold a person back, asked as a browser does. Not for the main thread: the page needs it to answer.
fn has_unsaved(app: &AppHandle) -> bool {
    match ask_page(app, "main", "!dispatchEvent(new Event('beforeunload', { cancelable: true }))") {
        Ok(unsaved) => unsaved == "true",
        Err(error) => error == RecvTimeoutError::Timeout, // a page that hangs cannot say what it holds
    }
}

/// What a script of ours gives in a window's page, as JSON.
fn ask_page(app: &AppHandle, label: &'static str, script: &'static str) -> Result<String, RecvTimeoutError> {
    let (answer, answered) = mpsc::channel();
    let app = app.clone();
    on_main(&app.clone(), move || {
        if let Some(window) = app.get_webview_window(label) {
            let _ = window.eval_with_callback(script, move |said| {
                let _ = answer.send(said);
            });
        }
    });
    answered.recv_timeout(Duration::from_secs(2))
}

/// Calls `then` with whether to go on. False: a question is open already, and this one was not asked.
pub fn ask(then: impl FnOnce(bool) + Send + 'static) -> bool {
    let Some(app) = APP.get() else { return false };
    let shell = shell(app);
    if shell.asking.swap(true, SeqCst) {
        return false;
    }
    thread::spawn(move || {
        let go = !has_unsaved(app)
            || match &shell.test {
                Some(test) => test.goes_on(),
                None => {
                    to_front(app); // the window can be minimized or hidden when the Dock or a logout asks
                    window(app).is_none_or(|window| words::go_on(&window))
                }
            };
        shell.asking.store(false, SeqCst);
        then(go);
    });
    true
}

fn quit(app: &AppHandle) {
    let app = app.clone();
    ask(move |go| if go { app.exit(0) });
}

fn reload(app: &AppHandle) {
    let app = app.clone();
    ask(move |go| if let (true, Some(window)) = (go, window(&app)) { drop(window.reload()) });
}

#[cfg(target_os = "macos")]
fn on_main(_: &AppHandle, work: impl FnOnce() + Send + 'static) {
    mac::on_main(work);
}

#[cfg(not(target_os = "macos"))]
fn on_main(app: &AppHandle, work: impl FnOnce() + Send + 'static) {
    let _ = app.run_on_main_thread(work);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_service_that_does_not_come_is_ended_and_one_that_came_is_not() {
        let (ended, was_ended) = mpsc::channel();
        let there = limit(Duration::from_millis(50), {
            let ended = ended.clone();
            move || ended.send("late").unwrap()
        });
        assert_eq!(was_ended.recv_timeout(Duration::from_secs(5)), Ok("late"));
        drop(there);
        drop(limit(Duration::from_millis(50), move || ended.send("there").unwrap()));
        assert_eq!(was_ended.recv_timeout(Duration::from_millis(300)), Err(RecvTimeoutError::Disconnected));
    }
}
