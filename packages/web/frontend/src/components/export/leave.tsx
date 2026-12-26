import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useI18n, type MessageKey } from "@/i18n";
import { navigate } from "@/lib/router";

/** Asks before the page is left while something typed is in no file yet: by a link, the back button, or the tab. */
export function LeaveGuard({ active, body = "export.leave.body", go = "export.leave.go" }: { active: boolean; body?: MessageKey; go?: MessageKey }) {
  const { t } = useI18n();
  const [target, setTarget] = useState<string>();
  const here = useRef(window.location.hash);
  const leaving = useRef(false);
  useEffect(() => {
    if (!active) return;
    let { length } = window.history;
    // This comes before the `hashchange` that the router waits for. By then the address is the old one again.
    const changed = () => {
      if (leaving.current || window.location.hash === here.current) return;
      const next = window.location.hash;
      // After a link, its entry becomes this page's. After the back button, the page before keeps its entry.
      if (window.history.length > length) window.history.replaceState(null, "", here.current);
      else window.history.pushState(null, "", here.current);
      length = window.history.length;
      setTarget(next.replace(/^#/, ""));
    };
    const closing = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("popstate", changed);
    window.addEventListener("beforeunload", closing);
    return () => {
      window.removeEventListener("popstate", changed);
      window.removeEventListener("beforeunload", closing);
    };
  }, [active]);
  const stay = () => setTarget(undefined);
  return (
    <Dialog open={target !== undefined} onClose={stay} title={t("export.leave.title")}>
      <p>{t(body)}</p>
      <div className="mt-5 flex flex-wrap justify-end gap-3">
        <Button
          variant="outline"
          onClick={() => {
            leaving.current = true;
            setTarget(undefined);
            navigate(target || "/");
          }}
        >
          {t(go)}
        </Button>
        <Button data-focus-first onClick={stay}>
          {t("export.leave.stay")}
        </Button>
      </div>
    </Dialog>
  );
}
