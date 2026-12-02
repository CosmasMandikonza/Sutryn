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
        {/* Editorial Surgical Radiography Landing Page (owns its own sticky header) */}
        <Route path="/" element={<LandingPage />} />

        {/* Full-screen Surgical Radiography workspace (owns its own compact header) */}
        <Route path="/cases/:caseId" element={<WorkspacePage />} />

        {/* Standard Surgical Radiography app-shell routes */}
        <Route
          path="*"
          element={
            <AppShell>
              <Routes>
                <Route path="/cases" element={<CasesPage />} />
                <Route path="/cases/new" element={<NewCasePage />} />
                <Route
                  path="*"
                  element={
                    <div className="flex flex-col items-center justify-center min-h-[calc(100vh-3.5rem)] gap-3 text-center">
                      <p className="text-sm font-medium" style={{ color: "var(--rad-ink)" }}>
                        Page not found
                      </p>
                      <a
                        href="/"
                        className="text-xs no-underline hover:underline"
                        style={{ color: "var(--rad-accent-text)", fontFamily: "var(--font-mono)" }}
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
