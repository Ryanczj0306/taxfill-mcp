import { PageHeader } from "@/components/common";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { Link } from "@/lib/router";

export function MissingPage() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader title={t("missing.title")} intro={t("missing.body")} />
      <Button asChild variant="outline">
        <Link to="/">{t("common.back_home")}</Link>
      </Button>
    </>
  );
}
