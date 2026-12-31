import { useMemo, type ComponentProps } from "react";
import { SearchSelect } from "@/components/search-select";
import { useI18n } from "@/i18n";
import { countries } from "@/lib/places";

export const LIKELY = ["CN", "IN", "KR", "TW", "JP", "CA", "MX", "BR"];
const NONE: string[] = [];
/** Every country, found by typing its name in Chinese or English. Those that people here come from most often stand first. */
export function CountrySelect({ without = NONE, ...props }: Omit<ComponentProps<typeof SearchSelect>, "options" | "common"> & { without?: string[] }) {
  const { t, locale } = useI18n();
  const options = useMemo(() => countries(locale).filter(({ code }) => !without.includes(code)), [locale, without]);
  const common = useMemo(() => ({ label: t("country.common"), rest: t("country.all"), codes: LIKELY }), [locale]);
  return <SearchSelect {...props} options={options} common={common} />;
}
