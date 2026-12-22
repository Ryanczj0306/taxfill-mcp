import { ArrowText, BulletList, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import { Link } from "@/lib/router";

export type SoonArea = "documents" | "identity" | "calculation" | "history";
const PRACTICE_STEP: Record<SoonArea, number> = { identity: 1, documents: 2, calculation: 3, history: 4 };

/** An area this version does not have yet: what it will do, and where to see something like it today. */
export function SoonPage({ area }: { area: SoonArea }) {
  const { t } = useI18n();
  return (
    <>
      <PageHeader
        title={t(`nav.${area}`)}
        intro={t(`soon.${area}.intro`)}
        aside={<Badge className="mt-2">{t("badge.coming")}</Badge>}
      />
      <div className="grid gap-4 md:grid-cols-5">
        <Card className="space-y-4 bg-transparent md:col-span-3">
          <CardTitle>{t("soon.coming")}</CardTitle>
          <BulletList items={[t(`soon.${area}.1`), t(`soon.${area}.2`), t(`soon.${area}.3`)]} />
        </Card>
        <section className="flex flex-col items-start gap-4 rounded-2xl bg-accent-soft p-5 sm:p-6 md:col-span-2">
          <CardTitle>{t("soon.meanwhile")}</CardTitle>
          <p>{t(`soon.${area}.practice`)}</p>
          <Button asChild className="mt-auto">
            <Link to={`/practice/${PRACTICE_STEP[area]}`}>
              <ArrowText>{t(`soon.${area}.step`)}</ArrowText>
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
