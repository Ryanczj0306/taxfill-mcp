import { useMemo } from "react";
import { Sources } from "@/components/common";
import { behind, byCause, keyOf, linesOf, stepOf, type Computed } from "@/components/checkup/difference";
import { Trio } from "@/components/checkup/parts";
import type { CheckupView, LineDiff, Ref } from "@/components/checkup/types";
import type { Words } from "@/components/checkup/words";
import { isZero } from "@/lib/format";

/** Every difference with everything behind it open: paper has nothing to click. What only follows from one stands below it. */
export function PrintedDifferences({ words, view }: { words: Words; view: CheckupView }) {
  const computed = useMemo(() => linesOf(view), [view]);
  const { roots, others } = useMemo(() => byCause(view.line_diffs), [view]);
  return (
    <div className="space-y-6">
      {roots.map(({ diff, followers }) => (
        <div key={keyOf(diff)} className="space-y-4 rounded-2xl border border-line bg-surface p-5 sm:p-6">
          <One words={words} view={view} computed={computed} diff={diff} />
          {followers.length > 0 && <Followers words={words} diffs={followers} />}
        </div>
      ))}
      {others.length > 0 && <Followers words={words} diffs={others} />}
    </div>
  );
}

const result = (words: Words, diff: LineDiff) =>
  diff.source === null && isZero(diff.recomputed) ? words.t("results.lines.blank") : words.amount(diff, diff.recomputed);

function One({ words, view, computed, diff }: { words: Words; view: CheckupView; computed: Computed; diff: LineDiff }) {
  const { t } = words;
  const { leaves, citations } = behind(diff, computed, view);
  const step = diff.source && stepOf(diff.source, diff);
  const value = (at: Ref) => {
    const line = computed.get(keyOf(at));
    return line ? words.amount(at, line.amount) : t("results.lines.blank");
  };
  const lines = step?.inputs.filter((ref) => ref.line) ?? [];
  return (
    <article aria-labelledby={`report-${keyOf(diff)}`} className="space-y-3">
      <h3 id={`report-${keyOf(diff)}`} className="font-semibold">
        <span className="block text-fine font-normal text-muted">{words.spot(diff)}</span>
        {words.name(diff) ?? t("line.other")}
      </h3>
      <Trio
        cells={[
          { label: t("results.lines.filed"), value: words.amount(diff, diff.as_filed) },
          { label: t("results.lines.computed"), value: result(words, diff) },
          { label: t("results.lines.difference"), value: words.amount(diff, diff.difference, { sign: true }) },
        ]}
      />
      <div>
        <h4 className="text-small font-semibold">{t("report.why")}</h4>
        {diff.reasons.map((reason) => (
          <p key={reason.code + JSON.stringify(reason.params)}>{words.reason(reason, diff, diff.reasons.length === 1)}</p>
        ))}
        {diff.confirm && <p className="text-small text-muted">{t("results.confirm_first")}</p>}
      </div>
      <div className="text-small">
        <h4 className="font-semibold">{t("report.how")}</h4>
        <p>{step ? t(words.step(step.op)) : t("results.steps.blank")}</p>
        {lines.length > 0 && (
          <ul className="border-l-2 border-line pl-3">
            {lines.map((ref) => (
              <li key={keyOf(ref)} className="tabular-nums">
                {t("answer.pair", { name: [words.spot(ref), words.name(ref)].filter(Boolean).join(" · "), value: value(ref) })}
              </li>
            ))}
          </ul>
        )}
      </div>
      {leaves.length > 0 && (
        <div className="text-small">
          <h4 className="font-semibold">{t("report.from")}</h4>
          <p>{words.several(leaves.map((ref) => (ref.document_id ? words.paperBox(ref) : words.question(ref.question))))}</p>
        </div>
      )}
      <Sources citations={citations} />
    </article>
  );
}

function Followers({ words, diffs }: { words: Words; diffs: LineDiff[] }) {
  const { t } = words;
  return (
    <div className="border-t border-line pt-3 text-small">
      <h4 className="mb-1 font-semibold">{t("report.diffs.follow")}</h4>
      <ul className="space-y-2">
        {diffs.map((diff) => (
          <li key={keyOf(diff)}>
            <p>
              {words.place(diff)} · {words.name(diff) ?? t("line.other")}
            </p>
            <p className="tabular-nums text-muted">
              {t("report.moved", {
                filed: words.amount(diff, diff.as_filed), now: result(words, diff), difference: words.amount(diff, diff.difference, { sign: true }),
              })}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
