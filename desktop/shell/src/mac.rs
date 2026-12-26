//! Quit in the Dock, a logout and a shutdown all come as `terminate:`, and tao lets them end the app without a question.
//! AppKit asks the app's delegate before, if it has a method for that. This adds the method.
use dispatch2::DispatchQueue;
use objc2::runtime::{AnyObject, Imp, Sel};
use objc2::{MainThreadMarker, ffi, msg_send, sel};
use objc2_app_kit::{NSApplication, NSApplicationTerminateReply};

/// Tauri's own way to the main thread waits while AppKit waits for the answer below; the system's does not.
pub fn on_main(work: impl FnOnce() + Send + 'static) {
    DispatchQueue::main().exec_async(work);
}

extern "C-unwind" fn should_terminate(_: &AnyObject, _: Sel, _: &AnyObject) -> NSApplicationTerminateReply {
    let asked = crate::ask(|go| {
        on_main(move || {
            if let Some(main) = MainThreadMarker::new() {
                NSApplication::sharedApplication(main).replyToApplicationShouldTerminate(go);
            }
        });
    });
    if asked { NSApplicationTerminateReply::TerminateLater } else { NSApplicationTerminateReply::TerminateCancel }
}

pub fn ask_before_quit() {
    let Some(main) = MainThreadMarker::new() else { return };
    let Some(delegate) = NSApplication::sharedApplication(main).delegate() else { return };
    let class = AsRef::<AnyObject>::as_ref(&*delegate).class();
    type Method = extern "C-unwind" fn(&AnyObject, Sel, &AnyObject) -> NSApplicationTerminateReply;
    // SAFETY: the function has the arguments and the result that this method has ("Q@:@": unsigned long, self, _cmd, sender).
    unsafe {
        let method = std::mem::transmute::<Method, Imp>(should_terminate);
        ffi::class_addMethod(std::ptr::from_ref(class).cast_mut(), sel!(applicationShouldTerminate:), method, c"Q@:@".as_ptr());
    }
}

/// Quits as the Dock does: from the run loop itself. A call from inside tao or the main queue would block both.
pub fn terminate() {
    let app = objc2::class!(NSApplication);
    // SAFETY: sharedApplication exists since the window opened, and this method may be sent from any thread.
    unsafe {
        let app: &AnyObject = msg_send![app, sharedApplication];
        let () = msg_send![app, performSelectorOnMainThread: sel!(terminate:), withObject: None::<&AnyObject>, waitUntilDone: false];
    }
}
