import { Compass } from "lucide-react";
import { Link, Route, Routes } from "react-router-dom";
import { Page, Shell } from "./components/layout";
import { Notifications } from "./components/Notifications";
import { buttonClass, Empty, Panel } from "./components/ui";
import { useLiveConnection } from "./hooks/useLive";
import { Analyzer } from "./pages/Analyzer";
import { AutoClips } from "./pages/AutoClips";
import { Candidates } from "./pages/Candidates";
import { Dashboard } from "./pages/Dashboard";
import { History } from "./pages/History";
import { LiveCapture } from "./pages/LiveCapture";
import { Settings } from "./pages/Settings";

function NotFound() {
  return (
    <Page title="Page not found" description="That address does not match a StreamIQ page.">
      <Panel><Empty icon={Compass} title="Nothing here" action={<Link className={buttonClass("primary")} to="/">Go to Overview</Link>} /></Panel>
    </Page>
  );
}

export function App() {
  useLiveConnection();
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/live" element={<LiveCapture />} />
        <Route path="/auto" element={<AutoClips />} />
        <Route path="/candidates" element={<Candidates />} />
        <Route path="/analyzer" element={<Analyzer />} />
        <Route path="/history" element={<History />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
      <Notifications />
    </Shell>
  );
}
