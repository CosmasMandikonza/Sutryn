import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { LandingPage } from "./pages/LandingPage";
import { CasesPage } from "./pages/CasesPage";
import { NewCasePage } from "./pages/NewCasePage";
import { WorkspacePage } from "./pages/WorkspacePage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Full-screen Surgical Radiography workspace (owns its own compact header) */}
        <Route path="/cases/:caseId" element={<WorkspacePage />} />

        {/* Standard shell routes */}
        <Route
          path="*"
          element={
            <AppShell>
              <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route path="/cases" element={<CasesPage />} />
                <Route path="/cases/new" element={<NewCasePage />} />
                <Route
                  path="*"
                  element={
                    <div className="flex flex-col items-center justify-center min-h-[calc(100vh-3rem)] gap-3 text-center">
                      <p className="text-sm font-medium" style={{ color: "var(--color-ink)" }}>
                        Page not found
                      </p>
                      <a
                        href="/"
                        className="text-xs"
                        style={{ color: "var(--color-accent)", fontFamily: "var(--font-mono)" }}
                      >
                        ← Home
                      </a>
                    </div>
                  }
                />
              </Routes>
            </AppShell>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}
