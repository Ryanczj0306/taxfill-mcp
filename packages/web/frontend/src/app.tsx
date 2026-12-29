import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { AppProvider } from "@/app-context";
import { Shell } from "@/components/shell";
import { OnlyCheckup } from "@/components/only-checkup";
import { browserLanguage, LanguageProvider, localeOf, useI18n } from "@/i18n";
import { api, setLostHandler, type Language } from "@/lib/api";
import { parseRoute, useHash, type Route } from "@/lib/router";
import { openSession, type Boot } from "@/lib/session";
import { CalculationPage } from "@/pages/calculation";
import { CheckupPage } from "@/pages/checkup";
import { AmendmentPage } from "@/pages/checkup-amend";
import { DocumentsPage } from "@/pages/documents";
import { FiledPage } from "@/pages/filed";
import { ExportPage } from "@/pages/export";
import { StepsPage } from "@/pages/export-steps";
import { FormsPage } from "@/pages/forms";
import { HistoryPage } from "@/pages/history";
import { HomePage } from "@/pages/home";
import { InterviewPage } from "@/pages/interview";
import { PaperPage } from "@/pages/paper";
import { PickReturnPage } from "@/pages/pick";
import { PracticePage } from "@/pages/practice";
import { QuestionsPage } from "@/pages/questions";
import { ReportPage } from "@/pages/report";
import { ReturnPage, ReturnsPage } from "@/pages/returns";
import { SettingsPage } from "@/pages/settings";
import { MissingPage } from "@/pages/simple";
import { StatesPage } from "@/pages/states";
import { LostScreen, StartingScreen } from "@/pages/start";

/** `opening` starts before React does, because a token works only once. */
export function App({ opening }: { opening: Promise<Boot> }) {
  const [boot, setBoot] = useState<Boot>();
  const [choice, setChoiceState] = useState<Language | null>(null);
  const language = choice ?? browserLanguage();

  const take = useCallback((next: Boot) => {
    if (next.state === "ready") setChoiceState(next.settings.language);
    setBoot(next);
  }, []);
  useEffect(() => {
    let current = true;
    void opening.then((next) => current && take(next));
    setLostHandler((state) => setBoot({ state }));
    return () => {
      current = false;
    };
  }, [opening, take]);
  useLayoutEffect(() => {
    document.documentElement.lang = localeOf(language);
  }, [language]);

  const setChoice = useCallback(
    async (next: Language | null) => {
      const before = choice;
      setChoiceState(next);
      try {
        await api.saveSettings({ language: next });
      } catch (error) {
        setChoiceState(before);
        throw error;
      }
    },
    [choice],
  );

  return (
    <LanguageProvider language={language}>
      {boot === undefined ? (
        <StartingScreen />
      ) : boot.state === "ready" ? (
        <AppProvider app={boot.app} choice={choice} setChoice={setChoice}>
          <Pages />
        </AppProvider>
      ) : (
        <LostScreen
          boot={boot}
          onLanguage={setChoiceState}
          onRetry={() => {
            setBoot(undefined);
            void openSession().then(take);
          }}
        />
      )}
    </LanguageProvider>
  );
}

function Pages() {
  const hash = useHash();
  const route = parseRoute(hash);
  return (
    <Shell route={route} place={JSON.stringify(route)}>
      <Page route={route} />
    </Shell>
  );
}

function Page({ route }: { route: Route }) {
  const { t } = useI18n();
  switch (route.page) {
    case "home":
      return <HomePage />;
    case "returns":
      return <ReturnsPage />;
    case "return":
      return <ReturnPage key={route.id} id={route.id} />;
    case "practice":
      return <PracticePage step={route.step} />;
    case "settings":
      return <SettingsPage />;
    case "interview":
      return <InterviewPage key={route.id} {...route} />;
    case "papers":
      return <DocumentsPage key={route.id} {...route} />;
    case "filed":
      return (
        <OnlyCheckup id={route.id} title={t("checkup.part.filed")}>
          {/* Each part reads the return again: another window may have changed it. */}
          <FiledPage key={JSON.stringify(route)} {...route} />
        </OnlyCheckup>
      );
    case "questions":
      return (
        <OnlyCheckup id={route.id} title={t("checkup.part.questions")} of="figures">
          <QuestionsPage key={route.id} {...route} />
        </OnlyCheckup>
      );
    case "checkup":
      return (
        <OnlyCheckup id={route.id} title={t("checkup.part.results")}>
          <CheckupPage key={route.id} id={route.id} line={route.line} />
        </OnlyCheckup>
      );
    case "amend":
      return (
        <OnlyCheckup id={route.id} title={t("checkup.part.results")}>
          <AmendmentPage key={route.id} id={route.id} />
        </OnlyCheckup>
      );
    case "figures":
      return (
        <OnlyCheckup id={route.id} title={t("nav.calculation")} of="new">
          <CalculationPage key={route.id} id={route.id} />
        </OnlyCheckup>
      );
    case "states":
      return (
        <OnlyCheckup id={route.id} title={t("nav.states")} of="new">
          <StatesPage key={route.id} id={route.id} />
        </OnlyCheckup>
      );
    // A page of another goal is another one: its forms are others.
    case "forms":
      return (
        <OnlyCheckup id={route.id} title={t("nav.forms")} of="figures">
          <FormsPage key={`${route.id} ${route.goal}`} {...route} />
        </OnlyCheckup>
      );
    case "paper":
      return (
        <OnlyCheckup id={route.id} title={t("nav.forms")} of="figures">
          <PaperPage key={`${route.id} ${route.goal}`} {...route} />
        </OnlyCheckup>
      );
    case "export":
      return (
        <OnlyCheckup id={route.id} title={t("nav.export")} of="figures">
          <ExportPage key={`${route.id} ${route.goal}`} {...route} />
        </OnlyCheckup>
      );
    case "steps":
      return (
        <OnlyCheckup id={route.id} title={t("nav.export")} of="figures">
          <StepsPage key={`${route.id} ${route.goal}`} {...route} />
        </OnlyCheckup>
      );
    case "report":
      return (
        <OnlyCheckup id={route.id} title={t("checkup.part.results")}>
          <ReportPage key={route.id} id={route.id} />
        </OnlyCheckup>
      );
    case "documents":
    case "identity":
    case "calculation":
      return <PickReturnPage key={route.page} area={route.page} />;
    case "history":
      return <HistoryPage />;
    case "missing":
      return <MissingPage />;
  }
}
