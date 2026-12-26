import { Plus } from "lucide-react";
import { useId, useRef, type ReactNode } from "react";
import { Checkbox, Choices, DateField, Field, Input, RowCard, Select, Suggestion } from "@/components/fields";
import { focusDate, useNewRow, type EditorProps } from "@/components/interview/editor";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n } from "@/i18n";
import {
  dependentProblem,
  EMPTY_DEPENDENT,
  EMPTY_LIVED,
  EMPTY_WORKED,
  stateRowProblem,
  type DependentRow,
  type DependentsDraft,
  type FormsDraft,
  type LivedRow,
  type StatesDraft,
  type WorkedRow,
} from "@/lib/answers";
import { addDays, isDay, seams } from "@/lib/days";
import { formatDate } from "@/lib/format";
import { STATES } from "@/lib/places";
import { questionText, stateOption } from "@/lib/text";

export function StatesEditor({ draft, onChange, showProblems, year }: EditorProps<StatesDraft>) {
  const { t } = useI18n();
  return (
    <div className="space-y-7">
      <StateRows
        title={t("states.lived")}
        rowTitle="states.lived_row"
        rows={draft.lived}
        empty={EMPTY_LIVED}
        onChange={(lived, now) => onChange({ ...draft, lived }, now)}
        none={draft.no_us_home}
        noneText={t("states.no_home")}
        onNone={(no_us_home) => onChange({ ...draft, lived: [], no_us_home }, true)}
        showProblems={showProblems}
        year={year}
        wholeYear
      />
      <StateRows<WorkedRow>
        title={t("states.worked")}
        rowTitle="states.worked_row"
        rows={draft.worked}
        empty={EMPTY_WORKED}
        onChange={(worked, now) => onChange({ ...draft, worked }, now)}
        none={draft.no_us_work}
        noneText={t("states.no_work")}
        onNone={(no_us_work) => onChange({ ...draft, worked: [], no_us_work }, true)}
        showProblems={showProblems}
        year={year}
      />
    </div>
  );
}

function StateRows<Row extends LivedRow>({
  title,
  rowTitle,
  rows,
  empty,
  onChange,
  none,
  noneText,
  onNone,
  showProblems,
  year,
  wholeYear = false,
}: {
  title: string;
  rowTitle: "states.lived_row" | "states.worked_row";
  rows: Row[];
  empty: Row;
  onChange: (rows: Row[], now?: boolean) => void;
  none: boolean;
  noneText: string;
  onNone: (none: boolean) => void;
  showProblems: boolean;
  year: number;
  /** A person lives somewhere on every day of the year, but need not have worked on each. */
  wholeYear?: boolean;
}) {
  const { t, locale } = useI18n();
  const area = useRef<HTMLElement>(null);
  const heading = useId();
  const focusRow = useNewRow(area, rows.length);
  const [first, last] = [`${year}-01-01`, `${year}-12-31`];
  const set = (at: number, change: Partial<Row>, now = false) =>
    onChange(rows.map((row, i) => (i === at ? { ...row, ...change } : row)), now);
  const day = (iso: string) => formatDate(iso, locale);
  const holes = wholeYear ? seams(rows.map((row) => (stateRowProblem(row) ? undefined : { start: row.start, end: row.ongoing ? null : row.end }))) : [];
  return (
    <section ref={area} aria-labelledby={heading}>
      <h4 id={heading} className="mb-2 font-medium">
        {title}
      </h4>
      <ol className="space-y-3">
        {rows.map((row, at) => {
          const problem = stateRowProblem(row);
          const shown = problem === "reversed" || showProblems ? problem : undefined;
          const before = rows[at - 1];
          const follows = before && !before.ongoing && isDay(before.end) && before.end < last ? addDays(before.end, 1) : undefined;
          return (
            <li key={at} data-row={at}>
              <RowCard
                title={t(rowTitle, { n: at + 1 })}
                onRemove={() => {
                  focusRow(-1);
                  onChange(rows.filter((_, i) => i !== at), true);
                }}
              >
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label={t("states.state")} className="sm:col-span-2" problem={shown === "state" && t("row.problem.state")}>
                    {(ids) => (
                      <StateSelect value={row.state} onPick={(state) => set(at, { state } as Partial<Row>, true)} {...ids} />
                    )}
                  </Field>
                  <div>
                    <DateField
                      label={t("states.from")}
                      value={row.start}
                      onChange={(start) => set(at, { start } as Partial<Row>)}
                      problem={shown === "start" && t("row.problem.date")}
                    />
                    {!isDay(row.start) && follows && (
                      <Suggestion
                        onClick={() => {
                          set(at, { start: follows } as Partial<Row>, true);
                          focusDate(area, at);
                        }}
                      >
                        {t("visa.use_day_after", { date: day(follows) })}
                      </Suggestion>
                    )}
                  </div>
                  <div>
                    {!row.ongoing && (
                      <DateField
                        label={t("states.to")}
                        value={row.end}
                        onChange={(end) => set(at, { end } as Partial<Row>)}
                        problem={
                          (shown === "end" && t("row.problem.date")) || (shown === "reversed" && t("row.problem.reversed"))
                        }
                      />
                    )}
                    <Checkbox
                      label={t("states.ongoing")}
                      checked={row.ongoing}
                      onChange={(event) => set(at, { ongoing: event.target.checked } as Partial<Row>, true)}
                    />
                  </div>
                  {!isDay(row.start) && !isDay(row.end) && rows.length === 1 && (
                    <div className="sm:col-span-2 sm:-mt-3">
                      <Suggestion
                        onClick={() => {
                          set(at, { start: first, end: last } as Partial<Row>, true);
                          focusDate(area, at);
                        }}
                      >
                        {t("states.all_year", { year })}
                      </Suggestion>
                    </div>
                  )}
                  {"remote" in row && (
                    <div className="space-y-2 sm:col-span-2">
                      <Checkbox
                        label={t("states.remote")}
                        checked={row.remote === true}
                        onChange={(event) =>
                          set(
                            at,
                            { remote: event.target.checked, ...(!event.target.checked && { employer_state: "" }) } as unknown as Partial<Row>,
                            true,
                          )
                        }
                      />
                      {(row.remote === true || (row as unknown as WorkedRow).employer_state !== "") && (
                        <Field label={t("states.employer")} hint={t("states.employer_hint")}>
                          {(ids) => (
                            <StateSelect
                              value={String((row as unknown as WorkedRow).employer_state)}
                              onPick={(employer_state) => set(at, { employer_state } as unknown as Partial<Row>, true)}
                              {...ids}
                            />
                          )}
                        </Field>
                      )}
                    </div>
                  )}
                </div>
              </RowCard>
              {holes
                .filter((seam) => Math.max(seam.before, seam.after) === at)
                .map((seam) =>
                  seam.kind === "open" ? null : (
                    <p
                      key={seam.kind + seam.before}
                      role="note"
                      className="mt-3 border-l-4 border-accent bg-accent-soft px-4 py-2.5 text-small"
                    >
                      {t(`states.${seam.kind}`, { from: day(seam.from), to: day(seam.to) })}
                    </p>
                  ),
                )}
            </li>
          );
        })}
      </ol>
      {!none && (
        <Button
          variant="outline"
          data-add
          className={rows.length > 0 ? "mt-3" : undefined}
          onClick={() => {
            focusRow(rows.length);
            onChange([...rows, empty]);
          }}
        >
          <Plus aria-hidden="true" />
          {t(rows.length > 0 ? "states.add_more" : "states.add")}
        </Button>
      )}
      {rows.length === 0 && (
        <Checkbox className="mt-1" label={noneText} checked={none} onChange={(event) => onNone(event.target.checked)} />
      )}
    </section>
  );
}

function StateSelect({ value, onPick, ...ids }: { value: string; onPick: (state: string) => void } & { id: string }) {
  const { t } = useI18n();
  return (
    <Select value={value} onChange={(event) => onPick(event.target.value)} {...ids}>
      <option value="">{t("choose")}</option>
      <option value="ABROAD">{t("state.ABROAD")}</option>
      {STATES.map((code) => (
        <option key={code} value={code}>
          {stateOption(t, code)}
        </option>
      ))}
    </Select>
  );
}

export function DependentsEditor({ question, draft, onChange, showProblems, labelledBy }: EditorProps<DependentsDraft>) {
  const { t } = useI18n();
  const area = useRef<HTMLDivElement>(null);
  const focusRow = useNewRow(area, draft.rows.length);
  const set = (at: number, change: Partial<DependentRow>, now = false) =>
    onChange({ ...draft, rows: draft.rows.map((row, i) => (i === at ? { ...row, ...change } : row)) }, now);
  const add = () => {
    focusRow(draft.rows.length);
    onChange({ any: true, rows: [...draft.rows, EMPTY_DEPENDENT] });
  };
  const pick = (
    at: number,
    field: "relationship" | "has_ssn" | "us_status",
    options: readonly string[],
    name: (code: string) => string,
    hint?: ReactNode,
  ) => (
    <Field label={t(`dependents.${field}`)} hint={hint}>
      {(ids) => (
        <Select value={draft.rows[at]![field]} onChange={(event) => set(at, { [field]: event.target.value }, true)} {...ids}>
          <option value="">{t("dependents.not_sure")}</option>
          {options.map((code) => (
            <option key={code} value={code}>
              {name(code)}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
  const usStatus = (code: string) => t(keyOr(`dependents.us_status.${code}`, "dependents.not_sure"));
  /** The rows with a yes from when the question held two in one. */
  const split = new Set((question.notes ?? []).flatMap(({ code, params }) => (code === "us_status_split" ? [params.row] : [])));
  const relationships = (stored: string) => [...new Set([...(question.options ?? []), ...(stored ? [stored] : [])])];
  const relationshipName = (code: string) => {
    const key = keyOr(`dependents.relationship.${code}`, "choose");
    return key === "choose" ? code : t(key);
  };
  return (
    <div ref={area} className="space-y-4">
      <Choices
        inline
        labelledBy={labelledBy}
        value={draft.any === null ? null : draft.any ? "yes" : "no"}
        onPick={(value) => {
          if (value === "yes" && draft.rows.length === 0) add();
          else onChange({ ...draft, any: value === "yes" }, true);
        }}
        options={[
          { value: "yes", text: t("yes") },
          { value: "no", text: t("no") },
        ]}
      />
      {draft.any && (
        <>
          <ol className="space-y-3">
            {draft.rows.map((row, at) => {
              const shown = showProblems ? dependentProblem(row) : undefined;
              return (
                <li key={at} data-row={at}>
                  <RowCard
                    title={row.name.trim() || t("dependents.row", { n: at + 1 })}
                    onRemove={() => {
                      focusRow(-1);
                      const rows = draft.rows.filter((_, i) => i !== at);
                      onChange({ any: rows.length > 0 ? true : null, rows }, true);
                    }}
                  >
                    <div className="grid gap-4 sm:grid-cols-2">
                      <Field label={t("dependents.name")} problem={shown === "name" && t("row.problem.name")}>
                        {(ids) => (
                          <Input
                            value={row.name}
                            maxLength={100}
                            autoComplete="off"
                            onChange={(event) => set(at, { name: event.target.value })}
                            {...ids}
                          />
                        )}
                      </Field>
                      {pick(at, "relationship", relationships(row.relationship), relationshipName)}
                      <DateField
                        label={t("dependents.born")}
                        value={row.born}
                        onChange={(born) => set(at, { born })}
                        problem={shown === "born" && t("row.problem.date")}
                      />
                      {pick(at, "has_ssn", ["yes", "no"], (code) => t(code as "yes"))}
                      <div className="sm:col-span-2">
                        {pick(
                          at,
                          "us_status",
                          ["us", "canada_mexico", "no"],
                          usStatus,
                          <>
                            {/* A phone cuts the long names in the closed list. */}
                            {row.us_status && <span className="block text-ink">{t("dependents.us_status.chosen", { name: usStatus(row.us_status) })}</span>}
                            {row.us_status === "" && split.has(at) && <span className="block text-ink">{t("code.us_status_split")}</span>}
                            {t("dependents.us_status.help")}
                          </>,
                        )}
                      </div>
                    </div>
                  </RowCard>
                </li>
              );
            })}
          </ol>
          <Button variant="outline" data-add onClick={add}>
            <Plus aria-hidden="true" />
            {t("dependents.add")}
          </Button>
        </>
      )}
    </div>
  );
}

export function FormsEditor({ question, draft, onChange, year }: EditorProps<FormsDraft>) {
  const { t } = useI18n();
  const years = question.years ?? [year - 1];
  const options = question.options ?? ["1040", "1040-NR", "dual_status", "not_filed", "unknown"];
  const name = (code: string) => questionText(t, question, `option.${code}`, year);
  return (
    <div className="max-w-96 space-y-4">
      {years.map((y) => (
        // The joint return with the choice for a spouse has a name that a closed list cuts off.
        <Field key={y} label={t("filed_forms.year", { year: y })} hint={draft[y] === "1040_with_6013_election" && name(draft[y])}>
          {(ids) => (
            <Select
              value={draft[y] ?? ""}
              onChange={(event) => onChange({ ...draft, [y]: event.target.value }, true)}
              {...ids}
            >
              <option value="">{t("choose")}</option>
              {options.map((code) => (
                <option key={code} value={code}>
                  {name(code)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ))}
    </div>
  );
}
