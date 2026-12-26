//! What happens with each address that the page asks for. The page has no other way to reach this program.
use tauri::Url;

#[derive(Debug, PartialEq, Clone, Copy)]
pub enum Act {
    Load,
    Browser,
    Print,
    ShowFile,
    Start,
    Refuse,
}

/// `port`: that of the service while its page is shown, None while one of our own two pages is.
pub fn act(url: &Url, port: Option<u16>) -> Act {
    match url.as_str() {
        "taxfill-shell:print" if port.is_some() => Act::Print,
        "taxfill-shell:show-file" if port.is_some() => Act::ShowFile,
        "taxfill-shell:start" if port.is_none() => Act::Start,
        _ if url.scheme() == "https" => Act::Browser,
        _ if port.map_or_else(|| is_own_page(url), |port| is_service(url, port)) => Act::Load,
        _ => Act::Refuse,
    }
}

/// The files of `ui`, which are inside this program. Windows has no other schemes than http for them.
pub fn is_own_page(url: &Url) -> bool {
    matches!((url.scheme(), url.host_str()), ("tauri", Some("localhost")) | ("http", Some("tauri.localhost")))
}

pub fn is_service(url: &Url, port: u16) -> bool {
    url.scheme() == "http"
        && url.host_str() == Some("127.0.0.1")
        && url.port() == Some(port)
        && url.username().is_empty()
        && url.password().is_none()
}

/// A file that the page has made: "blob:http://127.0.0.1:<port>/<id>".
pub fn is_file_of_service(url: &Url, port: u16) -> bool {
    url.scheme() == "blob" && Url::parse(url.path()).is_ok_and(|inner| is_service(&inner, port))
}

/// The address in a line of the service, "http://127.0.0.1:<port>/#t=<token>", and nothing that only looks like it.
pub fn of_service(line: &str) -> Option<Url> {
    let url = Url::parse(line.trim()).ok()?;
    let token = url.fragment()?.strip_prefix("t=")?;
    (is_service(&url, url.port()?) && url.path() == "/" && url.query().is_none() && !token.is_empty()).then_some(url)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(url: &str, port: Option<u16>) -> Act {
        act(&Url::parse(url).unwrap(), port)
    }

    #[test]
    fn the_page_stays_with_its_service() {
        for url in ["http://127.0.0.1:5001/", "http://127.0.0.1:5001/#/returns/r_1"] {
            assert_eq!(at(url, Some(5001)), Act::Load);
            assert_eq!(at(url, None), Act::Refuse);
        }
        for url in [
            "http://127.0.0.1:5002/", "http://127.0.0.1/", "http://localhost:5001/", "http://a@127.0.0.1:5001/",
            "http://127.0.0.1.example.com:5001/", "http://example.com/", "ws://127.0.0.1:5001/", "file:///etc/hosts",
            "data:text/html,x", "javascript:alert(1)", "about:blank", "blob:http://127.0.0.1:5001/x", "mailto:a@example.com",
            "tauri://localhost/index.html", "x-apple.systempreferences:x",
        ] {
            assert_eq!(at(url, Some(5001)), Act::Refuse, "{url}");
        }
    }

    #[test]
    fn https_goes_to_the_browser_and_our_words_are_exact() {
        assert_eq!(at("https://www.irs.gov/", Some(5001)), Act::Browser);
        assert_eq!(at("https://127.0.0.1:5001/", Some(5001)), Act::Browser);
        assert_eq!(at("taxfill-shell:print", Some(5001)), Act::Print);
        assert_eq!(at("taxfill-shell:show-file", Some(5001)), Act::ShowFile);
        assert_eq!(at("taxfill-shell:start", None), Act::Start);
        assert_eq!(at("tauri://localhost/index.html#stopped", None), Act::Load);
        for url in [
            "taxfill-shell:print?/etc/hosts", "taxfill-shell://print", "taxfill-shell:show-file/../x", "taxfill-shell:show-file#x",
            "taxfill-shell:start", "taxfill-shell:", "taxfill-shell:PRINT", "taxfill-shell:self-test#x",
        ] {
            assert_eq!(at(url, Some(5001)), Act::Refuse, "{url}");
        }
        assert_eq!(at("taxfill-shell:print", None), Act::Refuse);
    }

    #[test]
    fn only_files_of_the_page_are_saved() {
        let file = |url| is_file_of_service(&Url::parse(url).unwrap(), 5001);
        assert!(file("blob:http://127.0.0.1:5001/3f2a"));
        for url in ["blob:http://127.0.0.1:5002/3f2a", "blob:null/3f2a", "blob:https://example.com/x", "data:,x", "http://127.0.0.1:5001/x"] {
            assert!(!file(url), "{url}");
        }
    }

    #[test]
    fn the_address_of_the_service() {
        assert_eq!(of_service("  http://127.0.0.1:5001/#t=abc\r\n").unwrap().port(), Some(5001));
        for line in [
            "", "TaxFill is running", "http://127.0.0.1:5001/", "http://127.0.0.1:5001/#t=", "http://127.0.0.1:5001/x#t=a",
            "http://127.0.0.1/#t=a", "http://localhost:5001/#t=a", "http://a@127.0.0.1:5001/#t=a", "https://127.0.0.1:5001/#t=a",
            "http://127.0.0.1:99999/#t=a", "see http://127.0.0.1:5001/#t=a",
        ] {
            assert!(of_service(line).is_none(), "{line}");
        }
    }
}
