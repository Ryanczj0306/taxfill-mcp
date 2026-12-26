import { GoLink, SaidList, Section } from "@/components/checkup/parts";
import type { Problem } from "@/components/checkup/types";
import { missingList, problemList, type Words } from "@/components/checkup/words";
import { ArrowText, Sources } from "@/components/common";
import { Form8843Note } from "@/components/form-8843";
import { Button } from "@/components/ui/button";
import type { CalculationView, Form8843, FormsProblem } from "@/lib/forms";
import { Link } from "@/lib/router";

const isDraft = (p: FormsProblem) => p.kind === "amendment";
const isProblem = (p: FormsProblem): p is Problem => !isDraft(p);

/** Why there is no figure: what TaxFill does not work out and who can help, then what is missing, each by its name, with what
 *  it decides and the way to it. Nothing about the missing answers while they could not help. */
export function NoFigures({ words, problems, form8843, due }: { words: Words; problems: FormsProblem[]; form8843?: Form8843 | null; due?: CalculationView["due"] }) {
  const { t } = words;
  const outside = problems.filter(isProblem).filter((p) => p.kind === "out_of_scope");
  const missing = [...problemList(words, problems.filter(isProblem).filter((p) => p.kind !== "out_of_scope")), ...missingList(words, problems.filter(isDraft))];
  const first = missing.find(({ go }) => go)?.go;
  return (
    <div className="space-y-10">
      {form8843?.no_return && (
        <Section id="calculation-no-return" title={t("calc.no_return.title")}>
          <p className="max-w-[42rem]">{t("calc.no_return.body", { year: words.year })}</p>
          <p className="max-w-[42rem]">{t("calc.no_return.else")}</p>
          <GoLink go={words.link("documents")} />
          <Sources citations={form8843.no_return} />
        </Section>
      )}
      {outside.length > 0 && !form8843?.no_return && (
        <Section id="calculation-outside" title={t("results.not_covered.title")}>
          <p>{t("calc.outside.body")}</p>
          <SaidList items={problemList(words, outside)} />
          <div className="max-w-[42rem] space-y-2 rounded-xl bg-accent-soft px-4 py-3">
            {due && <p>{t(due.passed ? "calc.outside.due_passed" : "calc.outside.due", { date: words.day(due.date) })}</p>}
            <p>{words.sentences([t("calc.outside.help"), ...(words.nonresident ? [t("calc.outside.help.nonresident")] : []), t("calc.outside.kept")])}</p>
          </div>
        </Section>
      )}
      {form8843 && (
        <Section id="calculation-8843" title={t("f8843.title")}>
          <Form8843Note words={words} form={form8843} />
        </Section>
      )}
      {missing.length > 0 && (
        <Section id="calculation-open" title={t(outside.length > 0 ? "calc.open.also" : "results.open.title")}>
          <p>{t(outside.length > 0 ? "calc.open.also_body" : "results.open.body")}</p>
          <SaidList items={missing} />
          {first && outside.length === 0 && (
            <Button asChild>
              <Link to={first.to}>
                <ArrowText>{t("calc.open.start")}</ArrowText>
              </Link>
            </Button>
          )}
        </Section>
      )}
    </div>
  );
}
