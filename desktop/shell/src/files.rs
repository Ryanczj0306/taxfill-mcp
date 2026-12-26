//! Where a file of the page goes, and under which name.
use std::path::{Path, PathBuf};

/// The page makes nothing but PDFs, so every name ends in ".pdf", whatever it said before. What could lead to another folder,
/// hide the file or turn the letters of its name around is taken out.
fn safe_name(asked: &str) -> String {
    let last = asked.rsplit(['/', '\\']).next().unwrap_or_default();
    let name: String = last
        .chars()
        .filter(|c| !c.is_control() && !matches!(c, '\u{61c}' | '\u{200b}'..='\u{200f}' | '\u{2028}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}'))
        .map(|c| if r#":<>"|?*"#.contains(c) { '-' } else { c })
        .collect();
    let mut name = name.trim_start_matches(['.', ' ']).trim_end_matches(['.', ' ']);
    if let Some(end) = name.len().checked_sub(4)
        && name.get(end..).is_some_and(|ending| ending.eq_ignore_ascii_case(".pdf"))
    {
        name = &name[..end];
    }
    let name = name[..name.floor_char_boundary(200)].trim_end_matches(['.', ' ']); // a file system takes 255 bytes
    format!("{}.pdf", if name.is_empty() { "TaxFill" } else { name })
}

/// The place of a new file in `folder`. `proposed` is what the web view says, `is_taken` whether a name is taken in Downloads,
/// where the web view looked, and `also_taken` the files that are still on their way.
pub fn place(folder: &Path, proposed: &Path, is_taken: impl FnOnce(&str) -> bool, also_taken: &[PathBuf]) -> PathBuf {
    let name = proposed.file_name().unwrap_or_default().to_string_lossy();
    free_path(folder, &safe_name(&without_number(&name, is_taken)), also_taken)
}

/// The first of "name.pdf", "name 2.pdf", "name 3.pdf" that is not taken. A link that leads nowhere is taken too.
fn free_path(folder: &Path, name: &str, also_taken: &[PathBuf]) -> PathBuf {
    let stem = name.strip_suffix(".pdf").unwrap_or(name);
    let names = std::iter::once(name.to_owned()).chain((2u32..).map(|n| format!("{stem} {n}.pdf")));
    let mut paths = names.map(|name| folder.join(name));
    paths.find(|path| path.symlink_metadata().is_err() && !also_taken.contains(path)).unwrap_or_else(|| folder.join(name))
}

/// The web view proposes "name (1).pdf" when "name.pdf" is in Downloads. That number comes off again.
fn without_number(name: &str, is_taken: impl FnOnce(&str) -> bool) -> String {
    if let Some((stem, rest)) = name.rsplit_once(" (")
        && let Some((number, ending)) = rest.split_once(')')
        && number.parse::<u32>().is_ok()
        && is_taken(&format!("{stem}{ending}"))
    {
        return format!("{stem}{ending}");
    }
    name.to_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hostile_names() {
        for (asked, name) in [
            ("TaxFill-2025-Form-1040.pdf", "TaxFill-2025-Form-1040.pdf"),
            ("报税 2025.PDF", "报税 2025.pdf"),
            ("../../.ssh/authorized_keys", "authorized_keys.pdf"),
            ("..\\..\\x.pdf", "x.pdf"),
            ("..", "TaxFill.pdf"),
            ("", "TaxFill.pdf"),
            (".pdf", "pdf.pdf"),
            (".hidden.pdf", "hidden.pdf"),
            ("Return.app", "Return.app.pdf"),
            ("run.command", "run.command.pdf"),
            ("a\0b\n\u{7f}c\u{202e}fdp.exe", "abcfdp.exe.pdf"),
            ("a:b.pdf . ", "a-b.pdf"),
            ("税", "税.pdf"),
        ] {
            assert_eq!(safe_name(asked), name, "{asked:?}");
        }
        let long = safe_name(&"税".repeat(500));
        assert!(long.len() <= 204 && long.ends_with("税.pdf"));
    }

    #[test]
    fn nothing_is_written_over() {
        let folder = std::env::temp_dir().join(format!("taxfill-files-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let free = |also: &[PathBuf]| free_path(&folder, "a.pdf", also).file_name().unwrap().to_str().unwrap().to_owned();
        assert_eq!(free(&[]), "a.pdf");
        assert_eq!(free(&[folder.join("a.pdf")]), "a 2.pdf");
        std::fs::write(folder.join("a.pdf"), "").unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink("/nowhere", folder.join("a 2.pdf")).unwrap();
        #[cfg(unix)]
        assert_eq!(free(&[]), "a 3.pdf");
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn a_safe_name_in_our_folder_whatever_the_web_view_says() {
        let at = |proposed: &str| place(Path::new("/nowhere/ours"), Path::new(proposed), |name| name == "a.app", &["/nowhere/ours/a.app.pdf".into()]);
        assert_eq!(at("/Users/x/Downloads/run.command"), Path::new("/nowhere/ours/run.command.pdf"));
        assert_eq!(at("/Users/x/Downloads/a (1).app"), Path::new("/nowhere/ours/a.app 2.pdf"));
        assert_eq!(at("/.."), Path::new("/nowhere/ours/TaxFill.pdf"));
    }

    #[test]
    fn the_number_of_the_web_view() {
        assert_eq!(without_number("a (1).pdf", |name| name == "a.pdf"), "a.pdf");
        assert_eq!(without_number("a (1).pdf", |_| false), "a (1).pdf");
        assert_eq!(without_number("a (x).pdf", |_| true), "a (x).pdf");
    }
}
