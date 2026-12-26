import type { Words } from "@/components/checkup/words";
import { OutsideLink, Sources } from "@/components/common";
import { today } from "@/lib/days";
import type { Form8843 } from "@/lib/forms";
import { safeUrl } from "@/lib/format";

/** Who has to send a Form 8843, and by when and where to if no return goes with it. `packed`: the person's own is in the packet. */
export function Form8843Note({ words, form, packed = false }: { words: Words; form: Form8843; packed?: boolean }) {
  const { t } = words;
  const url = safeUrl(form.form);
  const day = { date: words.day(form.alone_by) };
  return (
    <div className="max-w-[42rem] space-y-2">
      <p>{packed ? t("f8843.packed") : words.sentences([t("f8843.who", { people: words.join(form.people.map(words.person)) }), t("f8843.children")])}</p>
      <p>{t(form.address ? "f8843.alone" : "f8843.alone_no_address", day)}</p>
      {form.address && (
        <address lang="en" className="w-fit rounded-xl border border-field px-4 py-3 font-semibold not-italic">
          {/* Nobody should copy half of a ZIP code. */}
          {form.address.split(/(\d{5}-\d{4})/).map((part, i) => (i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part))}
        </address>
      )}
      {form.alone_by < today() && <p>{t("f8843.passed")}</p>}
      {url && (
        <p className="text-small">
          <OutsideLink url={url}>{t("f8843.open")}</OutsideLink>
        </p>
      )}
      <Sources citations={form.citations} />
    </div>
  );
}
