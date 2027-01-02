import { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Shell } from "./components/Shell";
import { Spinner, Toaster } from "./components/ui";
import s from "./components/Shell.module.css";
import { startEvents } from "./lib/events";
import { Activity } from "./pages/Activity";
import { Create } from "./pages/Create";
import { Library } from "./pages/Library";
import { Workflows } from "./pages/Workflows";

// The canvas (React Flow) is only loaded when a workflow or run is opened.
const WorkflowEditor = lazy(() => import("./pages/WorkflowEditor").then((m) => ({ default: m.WorkflowEditor })));
const RunView = lazy(() => import("./pages/RunView").then((m) => ({ default: m.RunView })));
const Video = lazy(() => import("./pages/Video").then((m) => ({ default: m.Video })));

export function App() {
  useEffect(() => startEvents(), []);
  return (
    <BrowserRouter>
      <Shell>
        <Suspense
          fallback={
            <div className={s.routeLoading} role="status" aria-live="polite">
              <Spinner size={22} />
              <span>Loading workspace…</span>
            </div>
          }
        >
          <Routes>
            <Route path="/" element={<Create />} />
            <Route path="/workflows" element={<Workflows />} />
            <Route path="/workflows/:id" element={<WorkflowEditor />} />
            <Route path="/video" element={<Video />} />
            <Route path="/video/:id" element={<Video />} />
            <Route path="/video3d/*" element={<Navigate to="/video" replace />} />
            <Route path="/runs/:id" element={<RunView />} />
            <Route path="/activity" element={<Activity />} />
            <Route path="/library" element={<Library />} />
            <Route path="*" element={<Create />} />
          </Routes>
        </Suspense>
      </Shell>
      <Toaster />
    </BrowserRouter>
  );
}
