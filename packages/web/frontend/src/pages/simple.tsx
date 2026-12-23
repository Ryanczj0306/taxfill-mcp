import { ArrowText, BulletList, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import { Link } from "@/lib/router";

/** History, which this version does not have yet: what it will do, and where to see something like it today. */
export function SoonPage() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader
        title={t("nav.history")}
        intro={t("soon.history.intro")}
        aside={<Badge className="mt-2">{t("badge.coming")}</Badge>}
      />
      <div className="grid gap-4 md:grid-cols-5">
        <Card className="space-y-4 bg-transparent md:col-span-3">
          <CardTitle>{t("soon.coming")}</CardTitle>
          <BulletList items={[t("soon.history.1"), t("soon.history.2"), t("soon.history.3")]} />
        </Card>
        <section className="flex flex-col items-start gap-4 rounded-2xl bg-accent-soft p-5 sm:p-6 md:col-span-2">
          <CardTitle>{t("soon.meanwhile")}</CardTitle>
          <p>{t("soon.history.practice")}</p>
          <Button asChild className="mt-auto">
            <Link to="/practice/4">
              <ArrowText>{t("soon.history.step")}</ArrowText>
            </Link>
          </Button>
        </section>
      </div>
    </>
  );
}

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
