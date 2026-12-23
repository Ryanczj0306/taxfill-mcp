import { ChevronDown } from "lucide-react";
import { Checkbox } from "@/components/fields";
import { Badge } from "@/components/ui/badge";
import { useI18n } from "@/i18n";
import { groupItems } from "@/lib/item-groups";
import type { ItemsDraft } from "@/lib/return-questions";

/** A list to tick. Most people have nothing from it, so "None of these" comes first; what few people have is folded. */
export function ItemList({
  options,
  items,
  option,
  hint,
  none,
  onPick,
}: {
  options: string[];
  items: ItemsDraft;
  option: (code: string) => string;
  hint: (code: string) => string | undefined;
  none: string;
  onPick: (change: Pick<ItemsDraft, "picked" | "none">) => void;
}) {
  const { t } = useI18n();
  const { common, less } = groupItems(options);
  const row = (code: string) => (
    <Checkbox
      key={code}
      label={
        <>
          {option(code)}
          {hint(code) && <span className="block text-fine text-muted">{hint(code)}</span>}
        </>
      }
      checked={items.picked.includes(code)}
      onChange={(event) =>
        onPick({ none: false, picked: options.filter((o) => (o === code ? event.target.checked : items.picked.includes(o))) })
      }
    />
  );
  return (
    <>
      <div className="mb-2 border-b border-line pb-2">
        <Checkbox label={none} checked={items.none} onChange={(event) => onPick({ none: event.target.checked, picked: [] })} />
      </div>
      <div className="grid gap-x-6 sm:grid-cols-2">{common.map(row)}</div>
      {less.length > 0 && (
        <div className="mt-3">
          <h4 className="font-medium">{t("items.less_common")}</h4>
          <p className="text-small text-muted">{t("items.less_common_help")}</p>
          <div className="mt-2 divide-y divide-line rounded-xl border border-line">
            {less.map(({ group, items: codes }) => {
              const ticked = codes.filter((code) => items.picked.includes(code)).length;
              return (
                <details key={group} className="group/items">
                  <summary className="flex min-h-12 list-none items-center gap-2 px-4 py-2 text-small [&::-webkit-details-marker]:hidden">
                    <ChevronDown aria-hidden="true" className="size-4 shrink-0 text-accent transition-transform group-open/items:rotate-180" />
                    <span>{t(`items.group.${group}`)}</span>
                    {ticked > 0 && <Badge className="ml-auto border-accent text-accent">{t("items.ticked", { count: ticked })}</Badge>}
                  </summary>
                  <div className="grid gap-x-6 px-4 pb-3 sm:grid-cols-2">{codes.map(row)}</div>
                </details>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}
