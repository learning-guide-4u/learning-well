import { lazy } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router';
import { AppFrame } from '@/pages/AppFrame/AppFrame';
import { ConnectPage } from '@/pages/ConnectPage/ConnectPage';
import { HomePage } from '@/pages/HomePage/HomePage';
import { useAppSelector } from '@/store/store';

// Loaded when first opened, so that the first screen stays fast.
const TasksPage = lazy(() => import('@/pages/TasksPage/TasksPage'));
const NotesPage = lazy(() => import('@/pages/NotesPage/NotesPage'));
const CalendarPage = lazy(() => import('@/pages/CalendarPage/CalendarPage'));
const FilesPage = lazy(() => import('@/pages/FilesPage/FilesPage'));
const DocumentsPage = lazy(() => import('@/pages/DocumentsPage/DocumentsPage'));
const AskPage = lazy(() => import('@/pages/AskPage/AskPage'));
const QualityPage = lazy(() => import('@/pages/QualityPage/QualityPage'));
const ChatPage = lazy(() => import('@/pages/ChatPage/ChatPage'));
const JobsPage = lazy(() => import('@/pages/JobsPage/JobsPage'));
const MeetingsPage = lazy(() => import('@/pages/MeetingsPage/MeetingsPage'));
const DraftsPage = lazy(() => import('@/pages/DraftsPage/DraftsPage'));
const RunsPage = lazy(() => import('@/pages/RunsPage/RunsPage'));
const WorkflowsPage = lazy(() => import('@/pages/WorkflowsPage/WorkflowsPage'));
const BuilderPage = lazy(() => import('@/pages/BuilderPage/BuilderPage'));
const FlowHistoryPage = lazy(() => import('@/pages/FlowHistoryPage/FlowHistoryPage'));
const AssistantsPage = lazy(() => import('@/pages/AssistantsPage/AssistantsPage'));
const MemoryPage = lazy(() => import('@/pages/MemoryPage/MemoryPage'));
const RemindersPage = lazy(() => import('@/pages/RemindersPage/RemindersPage'));
const ApprovalsPage = lazy(() => import('@/pages/ApprovalsPage/ApprovalsPage'));
const RulesPage = lazy(() => import('@/pages/RulesPage/RulesPage'));
const AuditPage = lazy(() => import('@/pages/AuditPage/AuditPage'));
const PrivacyPage = lazy(() => import('@/pages/PrivacyPage/PrivacyPage'));
const UsagePage = lazy(() => import('@/pages/UsagePage/UsagePage'));
const MonitoringPage = lazy(() => import('@/pages/MonitoringPage/MonitoringPage'));
const ChecksPage = lazy(() => import('@/pages/ChecksPage/ChecksPage'));
const ModelsPage = lazy(() => import('@/pages/ModelsPage/ModelsPage'));
const TrashPage = lazy(() => import('@/pages/TrashPage/TrashPage'));
const SettingsPage = lazy(() => import('@/pages/SettingsPage/SettingsPage'));

export function App() {
  return (
    <Routes>
      <Route path="/connect" element={<ConnectPage />} />
      <Route element={<ConnectedArea />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/notes" element={<NotesPage />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/files" element={<FilesPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/ask" element={<AskPage />} />
        <Route path="/quality" element={<QualityPage />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/reminders" element={<RemindersPage />} />
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="/meetings" element={<MeetingsPage />} />
        <Route path="/drafts" element={<DraftsPage />} />
        <Route path="/runs" element={<RunsPage />} />
        <Route path="/workflows" element={<WorkflowsPage />} />
        <Route path="/workflows/edit" element={<BuilderPage />} />
        <Route path="/workflows/history" element={<FlowHistoryPage />} />
        <Route path="/assistants" element={<AssistantsPage />} />
        <Route path="/memory" element={<MemoryPage />} />
        <Route path="/approvals" element={<ApprovalsPage />} />
        <Route path="/rules" element={<RulesPage />} />
        <Route path="/audit" element={<AuditPage />} />
        <Route path="/privacy" element={<PrivacyPage />} />
        <Route path="/usage" element={<UsagePage />} />
        <Route path="/monitoring" element={<MonitoringPage />} />
        <Route path="/monitoring/quality" element={<ChecksPage />} />
        <Route path="/models" element={<ModelsPage />} />
        <Route path="/trash" element={<TrashPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

/** Sends the user to the connect screen until they have signed in. */
function ConnectedArea() {
  const isSignedIn = useAppSelector((state) => state.connection.isSignedIn);
  const { pathname } = useLocation();
  return isSignedIn ? <AppFrame /> : <Navigate to="/connect" replace state={{ from: pathname }} />;
}
