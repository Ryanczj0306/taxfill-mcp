import { SaidList, Section } from "@/components/checkup/parts";
import type { Problem } from "@/components/checkup/types";
import { missingList, problemList, type Words } from "@/components/checkup/words";
import { ArrowText } from "@/components/common";
import { Button } from "@/components/ui/button";
import type { FormsProblem } from "@/lib/forms";
import { Link } from "@/lib/router";

const isDraft = (p: FormsProblem) => p.kind === "amendment";
const isProblem = (p: FormsProblem): p is Problem => !isDraft(p);

/** Why there is no figure: what TaxFill does not work out and who can help, then what is missing, each by its name, with what
 *  it decides and the way to it. Nothing about the missing answers while they could not help. */
export function NoFigures({ words, problems }: { words: Words; problems: FormsProblem[] }) {
  const { t } = words;
  const outside = problems.filter(isProblem).filter((p) => p.kind === "out_of_scope");
  const missing = [...problemList(words, problems.filter(isProblem).filter((p) => p.kind !== "out_of_scope")), ...missingList(words, problems.filter(isDraft))];
  const first = missing.find(({ go }) => go)?.go;
  return (
    <div className="space-y-10">
      {outside.length > 0 && (
        <Section id="calculation-outside" title={t("results.not_covered.title")}>
          <p>{t("calc.outside.body")}</p>
          <SaidList items={problemList(words, outside)} />
          <p className="max-w-[42rem] rounded-xl bg-accent-soft px-4 py-3">{t("calc.outside.help")}</p>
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
