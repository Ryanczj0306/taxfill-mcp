//! `taxfill web` as a child of this program. It ends when its stdin closes, so it ends with this program however that ends.
use std::io::{self, BufRead, Read};
use std::path::Path;
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::thread::sleep;
use std::time::Duration;

use tauri::Url;

pub struct Service {
    child: Child,
    stdin: Option<ChildStdin>,
}

impl Service {
    pub fn start(python: &Path) -> io::Result<(Service, ChildStdout)> {
        Service::run(&mut command(python))
    }

    fn run(command: &mut Command) -> io::Result<(Service, ChildStdout)> {
        let mut child = command.stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
        let stdin = child.stdin.take();
        let out = child.stdout.take().ok_or(io::ErrorKind::BrokenPipe)?;
        Ok((Service { child, stdin }, out))
    }

    /// Closes its stdin, waits three seconds, then kills.
    pub fn stop(&mut self) {
        self.stdin = None;
        for _ in 0..60 {
            if !matches!(self.child.try_wait(), Ok(None)) {
                return;
            }
            sleep(Duration::from_millis(50));
        }
        self.kill();
    }

    pub fn kill(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// Python reads nothing from the environment (-I) and writes nothing into the signed app (-B).
fn command(python: &Path) -> Command {
    let mut command = Command::new(python);
    command.args(["-I", "-B", "-m", "taxfill_mcp.cli", "web", "--no-browser", "--stop-with-stdin"]);
    // From another folder the service could take a "taxfill-workspace" there, and our pages would name the wrong place.
    if let Some(home) = dirs::home_dir() {
        command.current_dir(home);
    }
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(&mut command, 0x0800_0000); // no console window
    command
}

/// Reads until a line is the address; None at the end. A line without an end is read in pieces, and none of it is kept.
pub fn read_address(out: &mut impl BufRead) -> Option<Url> {
    let mut line = Vec::new();
    loop {
        line.clear();
        if out.by_ref().take(4096).read_until(b'\n', &mut line).ok()? == 0 {
            return None;
        }
        if let Some(url) = str::from_utf8(&line).ok().and_then(crate::address::of_service) {
            return Some(url);
        }
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::io::BufReader;
    use std::time::Instant;

    fn sh(script: &str) -> (Service, BufReader<ChildStdout>) {
        let (service, out) = Service::run(Command::new("/bin/sh").args(["-c", script])).unwrap();
        (service, BufReader::new(out))
    }

    #[test]
    fn finds_the_address_among_other_lines() {
        let (mut service, mut out) = sh("head -c 9000 /dev/zero; printf '\\377\\nhello\\nhttp://127.0.0.1:5001/#t=a\\n'; cat");
        assert_eq!(read_address(&mut out).unwrap().port(), Some(5001));
        service.stop();
    }

    #[test]
    fn a_service_that_ends_or_says_something_else_has_no_address() {
        for script in ["exit 3", "echo hello; echo http://example.com/#t=a", "kill -9 $$"] {
            let (mut service, mut out) = sh(script);
            assert!(read_address(&mut out).is_none());
            service.stop();
        }
    }

    #[test]
    fn stops_at_once_with_its_stdin() {
        let (mut service, _out) = sh("exec cat");
        let begun = Instant::now();
        service.stop();
        assert!(begun.elapsed() < Duration::from_secs(1));
    }

    #[test]
    fn kills_what_does_not_stop() {
        let (mut service, mut out) = sh("trap '' TERM; exec sleep 60");
        let begun = Instant::now();
        service.stop();
        assert!(read_address(&mut out).is_none()); // its stdout is closed: it is gone
        assert!((3..6).contains(&begun.elapsed().as_secs()));
    }

    #[test]
    fn python_is_alone_and_in_the_home_folder() {
        let command = command(Path::new("/app/python3"));
        let given: Vec<_> = command.get_args().collect();
        assert_eq!(given, ["-I", "-B", "-m", "taxfill_mcp.cli", "web", "--no-browser", "--stop-with-stdin"]);
        assert_eq!(command.get_current_dir().map(Path::to_owned), dirs::home_dir());
    }

    #[test]
    fn a_program_that_is_not_there() {
        assert!(Service::start(Path::new("/nowhere/python3")).is_err());
    }
}
