//! The menus, in the language of the system, and the questions in both: only the page knows which one the person reads.
use std::sync::LazyLock;

use rfd::{MessageButtons, MessageDialog, MessageDialogResult, MessageLevel};
use tauri::menu::{AboutMetadata, Menu, MenuItem, PredefinedMenuItem as Item, Submenu};
use tauri::{AppHandle, WebviewWindow, Wry};

static CHINESE: LazyLock<bool> = LazyLock::new(|| sys_locale::get_locale().is_some_and(|language| language.starts_with("zh")));

pub fn say(chinese: &'static str, english: &'static str) -> &'static str {
    if *CHINESE { chinese } else { english }
}

pub fn menu(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let own = |id: &str, text: &str, key: Option<&str>| MenuItem::with_id(app, id, text, true, key);
    let about = AboutMetadata { name: Some("TaxFill".into()), version: Some(env!("CARGO_PKG_VERSION").into()), ..Default::default() };
    Menu::with_items(app, &[
        &Submenu::with_items(app, "TaxFill", true, &[
            &Item::about(app, Some(say("关于 TaxFill", "About TaxFill")), Some(about))?,
            &Item::separator(app)?,
            &Item::hide(app, Some(say("隐藏 TaxFill", "Hide TaxFill")))?,
            &Item::separator(app)?,
            &own("print", say("打印…", "Print…"), Some("CmdOrCtrl+P"))?,
            &Item::separator(app)?,
            &own("quit", say("退出 TaxFill", "Quit TaxFill"), Some("CmdOrCtrl+Q"))?,
        ])?,
        &Submenu::with_items(app, say("编辑", "Edit"), true, &[
            &Item::undo(app, Some(say("撤销", "Undo")))?,
            &Item::redo(app, Some(say("重做", "Redo")))?,
            &Item::separator(app)?,
            &Item::cut(app, Some(say("剪切", "Cut")))?,
            &Item::copy(app, Some(say("拷贝", "Copy")))?,
            &Item::paste(app, Some(say("粘贴", "Paste")))?,
            &Item::select_all(app, Some(say("全选", "Select All")))?,
        ])?,
        &Submenu::with_items(app, say("显示", "View"), true, &[
            &own("reload", say("重新载入", "Reload"), Some("CmdOrCtrl+R"))?,
            &Item::separator(app)?,
            &own("actual_size", say("实际大小", "Actual Size"), Some("CmdOrCtrl+0"))?,
            &own("zoom_in", say("放大", "Zoom In"), Some("CmdOrCtrl+="))?,
            &own("zoom_out", say("缩小", "Zoom Out"), Some("CmdOrCtrl+-"))?,
        ])?,
        &Submenu::with_items(app, say("窗口", "Window"), true, &[
            &Item::close_window(app, Some(say("关闭", "Close")))?,
            &Item::minimize(app, Some(say("最小化", "Minimize")))?,
        ])?,
        &Submenu::with_items(app, say("帮助", "Help"), true, &[&own("guide", say("TaxFill 使用说明", "TaxFill Guide"), None)?])?,
    ])
}

const UNSAVED: [&str; 4] = [
    "有内容还没有保存\nSomething is not saved",
    "你输入的内容里有一部分可能还没有保存。如果继续，这部分会丢失。\n\nSome of what you typed may not be saved yet. If you go on, it is lost.",
    "留在这里 Stay",
    "不保存，继续 Go On Without Saving",
];
const NOT_SAVED: [&str; 2] = [
    "文件没有保存下来\nThe file was not saved",
    "TaxFill 不能把文件写进“下载”文件夹。请看磁盘是否已满，以及“系统设置 > 隐私与安全性 > 文件与文件夹”里是否允许 TaxFill 使用“下载”文件夹，然后再保存一次。\n\n\
     TaxFill could not write the file into your Downloads folder. Check that the disk is not full, and that TaxFill may use the Downloads folder (System Settings > Privacy & Security > Files & Folders). Then save it again.",
];

/// Whether the person goes on although something is not saved. Return stays. Both dialogs hang on the window: without one
/// they would be a notice of the system that belongs to nobody.
pub fn go_on(window: &WebviewWindow) -> bool {
    let [title, text, stay, go] = UNSAVED;
    let answer = MessageDialog::new()
        .set_parent(window)
        .set_level(MessageLevel::Warning)
        .set_title(title)
        .set_description(text)
        .set_buttons(MessageButtons::OkCancelCustom(stay.into(), go.into()))
        .show();
    answer == MessageDialogResult::Custom(go.into())
}

pub fn not_saved(window: &WebviewWindow) {
    let [title, text] = NOT_SAVED;
    MessageDialog::new().set_parent(window).set_level(MessageLevel::Warning).set_title(title).set_description(text).show();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_text_of_a_dialog_is_in_both_languages() {
        for text in UNSAVED.iter().chain(&NOT_SAVED) {
            let chinese = text.chars().filter(|c| ('\u{4e00}'..='\u{9fff}').contains(c)).count();
            let english = text.split(|c: char| !c.is_ascii_alphabetic()).filter(|word| !word.is_empty() && *word != "TaxFill").count();
            assert!(chinese >= 4 && english >= 1, "{text}");
        }
    }
}
