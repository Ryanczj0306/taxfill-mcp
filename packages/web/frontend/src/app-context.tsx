import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type AppInfo, type Language, type ReturnRow } from "@/lib/api";

type Returns = { rows?: ReturnRow[]; error?: unknown };
type AppState = {
  app: AppInfo;
  /** null follows the browser. */
  choice: Language | null;
  setChoice: (choice: Language | null) => Promise<void>;
  returns: Returns;
  reloadReturns: () => Promise<void>;
  announce: (message: string) => void;
};

const AppContext = createContext<AppState | null>(null);

export function AppProvider({
  app,
  choice,
  setChoice,
  children,
}: Pick<AppState, "app" | "choice" | "setChoice"> & { children: ReactNode }) {
  const [returns, setReturns] = useState<Returns>({});
  const [message, setMessage] = useState({ text: "", turn: 0 });

  const reloadReturns = useCallback(async () => {
    try {
      setReturns({ rows: await api.returns() });
    } catch (error) {
      setReturns((before) => ({ ...before, error }));
    }
  }, []);
  const announce = useCallback((text: string) => setMessage((before) => ({ text, turn: before.turn + 1 })), []);

  const value = useMemo(
    () => ({ app, choice, setChoice, returns, reloadReturns, announce }),
    [app, choice, setChoice, returns, reloadReturns, announce],
  );
  return (
    <AppContext.Provider value={value}>
      {children}
      <div role="status" aria-live="polite" className="sr-only">
        {/* A new element each time, so the same sentence is read out again. */}
        <p key={message.turn}>{message.text}</p>
      </div>
    </AppContext.Provider>
  );
}

export function useApp(): AppState {
  const state = useContext(AppContext);
  if (!state) throw new Error("useApp needs AppProvider");
  return state;
}

/** Of a year that is not over, or whose forms are not final: nothing of it can be filed, and its last parts have names that
 *  say so. */
export const isEstimate = (app: AppInfo, row: Pick<ReturnRow, "kind" | "year">) =>
  row.kind === "new" && app.years.some((y) => y.year === row.year && y.goal === "estimate");
export function useIsEstimate(id: string): boolean {
  const { app, returns } = useApp();
  return returns.rows?.some((row) => row.id === id && isEstimate(app, row)) ?? false;
}

/** The saved returns, read again each time a page that lists them opens. `fresh` is true once that read is back. */
export function useReturns(): Returns & { fresh: boolean; reload: () => Promise<void> } {
  const { returns, reloadReturns } = useApp();
  const [fresh, setFresh] = useState(false);
  useEffect(() => {
    let current = true;
    void reloadReturns().then(() => current && setFresh(true));
    return () => {
      current = false;
    };
  }, [reloadReturns]);
  return { ...returns, fresh, reload: reloadReturns };
}
