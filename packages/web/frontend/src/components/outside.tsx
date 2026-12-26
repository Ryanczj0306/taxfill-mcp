import { useEffect, useState } from "react";
import { useApp } from "@/app-context";
import { useIsCheckup, useIsPrepared } from "@/components/only-checkup";
import { Alert } from "@/components/ui/alert";
import { useI18n } from "@/i18n";
import { api } from "@/lib/api";
import { formsApi, type Form8843, type FormsProblem } from "@/lib/forms";
import { afterSaving } from "@/lib/return-questions";
import { checkupPath, figuresPath, Link } from "@/lib/router";

const loadResults = afterSaving(api.checkup);
const loadFigures = afterSaving(formsApi.calculation);

/** TaxFill does not work this return out, whatever else is entered. */
export const isOutside = (view: { problems: FormsProblem[]; computed: unknown } | undefined): boolean =>
  view !== undefined && !view.computed && view.problems.some((p) => p.kind === "out_of_scope");

/** Why there is nothing to work out: no income at all, and so perhaps no return either. */
export const needsOnly8843 = (view: object | undefined): boolean => ((view as { form_8843?: Form8843 | null } | undefined)?.form_8843?.no_return?.length ?? 0) > 0;

/** Says so before more is typed, with the way to the reason. Nothing while the return can be worked out. */
export function OutsideNote({ id }: { id: string }) {
  const { t } = useI18n();
  const checkup = useIsCheckup(id);
  const prepared = useIsPrepared(id);
  const year = useApp().returns.rows?.find((row) => row.id === id)?.year ?? "";
  const [outside, setOutside] = useState<"outside" | "only_8843">();
  useEffect(() => {
    if (!checkup && !prepared) return;
    let current = true;
    // A failure says nothing about the return, and the pages of the figures show it.
    (checkup ? loadResults(id) : loadFigures(id)).then((view) => current && setOutside(!isOutside(view) ? undefined : needsOnly8843(view) ? "only_8843" : "outside"), () => {});
    return () => {
      current = false;
    };
  }, [id, checkup, prepared]);
  if (!outside) return null;
  return (
    <Alert>
      <p className="font-semibold">{t(`return.next.${outside}.title`)}</p>
      <p>{t(`return.next.${outside}.body`, { year })}</p>
      <Link to={prepared ? figuresPath(id) : checkupPath(id)} className="inline-flex min-h-11 items-center text-accent underline underline-offset-4 hover:text-accent-hover">
        {t(`return.next.${outside}.action`)}
      </Link>
    </Alert>
  );
}
