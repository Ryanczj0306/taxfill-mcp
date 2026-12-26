//! One TaxFill for each person: a second start brings the window of the first to the front, and ends.
use std::fs::{File, TryLockError};
use std::path::Path;

/// The file that says "TaxFill is open", locked as long as this program lives; None when another one has it. `show` runs for
/// each later start. Without a folder to write in there is no lock, and TaxFill opens all the same.
pub fn only_one(folder: &Path, show: impl Fn() + Send + 'static) -> Option<Option<File>> {
    let _ = std::fs::create_dir_all(folder);
    let Ok(file) = File::create(folder.join("open.lock")) else { return Some(None) };
    if matches!(file.try_lock(), Err(TryLockError::WouldBlock)) {
        #[cfg(unix)]
        let _ = std::os::unix::net::UnixStream::connect(folder.join("open.sock"));
        return None;
    }
    #[cfg(unix)]
    {
        let socket = folder.join("open.sock");
        let _ = std::fs::remove_file(&socket);
        if let Ok(starts) = std::os::unix::net::UnixListener::bind(socket) {
            std::thread::spawn(move || starts.incoming().flatten().for_each(|_| show()));
        }
    }
    #[cfg(not(unix))]
    let _ = show; // there a second start only ends
    Some(Some(file))
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::sync::mpsc;
    use std::time::Duration;

    #[test]
    fn the_second_start_calls_the_first() {
        let folder = std::env::temp_dir().join(format!("taxfill-one-{}", std::process::id()));
        let (shown, seen) = mpsc::channel();
        let first = only_one(&folder, move || shown.send(()).unwrap());
        assert!(first.is_some());
        assert!(only_one(&folder, || panic!()).is_none());
        seen.recv_timeout(Duration::from_secs(5)).unwrap();
        drop(first); // as after a kill: the lock is gone and the socket file is still there
        // A program that another test starts at this moment holds a copy of the lock until it runs.
        let (shown, seen) = mpsc::channel();
        let again = (0..100).find_map(|_| {
            std::thread::sleep(Duration::from_millis(20));
            let shown = shown.clone();
            only_one(&folder, move || shown.send(()).unwrap())
        });
        assert!(again.is_some());
        assert!(only_one(&folder, || panic!()).is_none());
        seen.recv_timeout(Duration::from_secs(5)).expect("a start after a kill is called too");
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
