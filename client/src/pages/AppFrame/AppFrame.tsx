import { lazy, Suspense, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router';
import { useGetUsageQuery } from '@/api/modelsApi';
import { useGetSafetyQuery } from '@/api/safetyApi';
import { useUpdateSettingsMutation } from '@/api/lumiApi';
import { useMarkSeenMutation } from '@/api/workApi';
import type { Tone } from '@/components/atoms/Pill/Pill';
import { Button } from '@/components/atoms/Button/Button';
import { Banner, type Problem } from '@/components/molecules/Banner/Banner';
import type { NavItem } from '@/components/organisms/NavRail/NavRail';
import { StatusMenu } from '@/components/organisms/StatusMenu/StatusMenu';
import { Toaster } from '@/components/organisms/Toaster/Toaster';
import { AppShell } from '@/components/templates/AppShell/AppShell';
import { DueReminders } from '@/components/organisms/DueReminders/DueReminders';
import { useBackendMonitor } from '@/hooks/useBackendMonitor';
import { useLiveFeed } from '@/hooks/useLiveFeed';
import type { ConnectionStatus } from '@/store/connectionSlice';
import { disconnect, useAppDispatch, useAppSelector } from '@/store/store';
import { shortAddress } from '@/utils/connection';
import { localZone } from '@/utils/dates';
import { formatTime } from '@/utils/formatTime';
import { showUsd } from '@/utils/money';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { describeSetting } from '@/utils/settings';
import { Shortcuts, type OpenWindow } from './Shortcuts';

// Loaded with the first question, because most of the time nothing has to be asked.
const ApprovalPopup = lazy(() => import('@/components/organisms/ApprovalCard/ApprovalPopup'));

/** Only areas that work. Each milestone adds its own. */
const NAVIGATION: NavItem[][] = [
  [
    { path: '/', label: 'Home', icon: 'sparkles' },
    { path: '/chat', label: 'Chat', icon: 'message-square' },
    { path: '/tasks', label: 'Tasks', icon: 'list-checks' },
    { path: '/notes', label: 'Notes', icon: 'sticky-note' },
    { path: '/calendar', label: 'Calendar', icon: 'calendar' },
    { path: '/files', label: 'Files', icon: 'folder' },
  ],
  [
    { path: '/documents', label: 'Documents', icon: 'book-open' },
    { path: '/ask', label: 'Ask your documents', icon: 'search' },
    { path: '/quality', label: 'Contradictions & quality', icon: 'chart-line' },
  ],
  [
    { path: '/meetings', label: 'Meeting notes', icon: 'users' },
    { path: '/drafts', label: 'Slides & email', icon: 'presentation' },
    { path: '/reminders', label: 'Reminders', icon: 'bell-ring' },
    { path: '/jobs', label: 'Jobs', icon: 'timer' },
    { path: '/runs', label: 'Runs', icon: 'history' },
  ],
  [
    { path: '/workflows', label: 'Workflows', icon: 'workflow' },
    { path: '/assistants', label: 'Assistants & tools', icon: 'bot' },
  ],
  [
    { path: '/approvals', label: 'Approvals & dry run', icon: 'hand' },
    { path: '/rules', label: 'Rules', icon: 'sliders-horizontal' },
    { path: '/audit', label: 'Audit log', icon: 'scroll-text' },
    { path: '/privacy', label: 'Privacy & your data', icon: 'shield-check' },
  ],
  [
    { path: '/memory', label: 'Memory', icon: 'brain' },
    { path: '/usage', label: 'Usage & cost', icon: 'coins' },
    { path: '/monitoring', label: 'Monitoring', icon: 'activity' },
    { path: '/models', label: 'Models', icon: 'cpu' },
    { path: '/trash', label: 'Trash', icon: 'trash-2' },
    { path: '/settings', label: 'Settings', icon: 'settings' },
  ],
];

const PILLS: Record<ConnectionStatus, [Tone, string]> = {
  connecting: ['neutral', 'Connecting…'],
  connected: ['success', 'Connected'],
  reconnecting: ['warning', 'Reconnecting…'],
  token_rejected: ['warning', 'Token rejected'],
  session_expired: ['warning', 'Session ended'],
  unreachable: ['error', 'Not reachable'],
};

/** Connects the app frame to the backend's state. The current screen appears inside it. */
export function AppFrame() {
  const dispatch = useAppDispatch();
  const { pathname, search } = useLocation();
  /** Here the questions are on the screen already. */
  const showsQuestions =
    pathname === '/approvals' ||
    (pathname === '/workflows/history' && new URLSearchParams(search).has('run'));
  const { address, reachableSince } = useAppSelector((state) => state.connection);
  const { connection, status, isReady, isChecking, checkNow } = useBackendMonitor();
  const [openedAt] = useState(Date.now);
  const [open, setOpen] = useState<OpenWindow>(null);
  const { active, unseen } = useLiveFeed();
  const { data: usage } = useGetUsageQuery(localZone(), { skip: !isReady });
  const [markSeen] = useMarkSeenMutation();
  const { data: safety } = useGetSafetyQuery(undefined, {
    skip: !isReady,
    pollingInterval: 30_000, // The live feed can fail while the rest works.
    skipPollingIfUnfocused: true,
  });
  const [updateSettings] = useUpdateSettingsMutation();
  const badges: Record<string, Pick<NavItem, 'badge' | 'counts'>> = {
    '/jobs': { badge: active },
    '/approvals': { badge: safety?.waiting, counts: 'waiting for you' },
    '/privacy': { badge: safety?.alerts, counts: 'new alerts' },
  };
  const navigation = NAVIGATION.map((group) =>
    group.map((item) => ({ ...item, ...badges[item.path] })),
  );
  const page = NAVIGATION.flat().find(
    ({ path }) => path === pathname || pathname.startsWith(`${path}/`),
  );

  const problems: Problem[] = []; // The most serious first.
  if (connection === 'unreachable') {
    problems.push({
      id: 'unreachable',
      tone: 'error',
      icon: 'wifi-off',
      title: 'Backend not reachable.',
      message: 'Retrying every 5 s.',
      action: { label: 'Retry now', onClick: checkNow },
    });
  }
  if (connection === 'token_rejected') {
    problems.push({
      id: 'token',
      tone: 'warning',
      icon: 'key-round',
      title: 'Token rejected.',
      message: 'It may have changed.',
      action: { label: 'Update token', onClick: () => dispatch(disconnect()) },
    });
  }
  if (connection === 'session_expired') {
    problems.push({
      id: 'session',
      tone: 'warning',
      icon: 'key-round',
      title: 'Your session has ended.',
      message: 'Sign in again with your access token.',
      action: { label: 'Sign in', onClick: () => dispatch(disconnect()) },
    });
  }
  if (status?.llm_key_problem) {
    problems.push({
      id: 'llm-key',
      tone: 'warning',
      icon: 'key-round',
      title: 'Your LLM key cannot be used yet.',
      message: status.llm_key_problem,
    });
  } else if (status && !status.llm_key_present) {
    problems.push({
      id: 'llm-key',
      tone: 'warning',
      icon: 'key-round',
      title: 'The LLM key is missing.',
      message:
        'Add one key of any provider, such as Claude, ChatGPT or Gemini. Until then, a chat only searches your notes and tasks.',
      steps: [
        'Open the .env file in the .lumi folder of your home folder.',
        'Put your key behind LLM_API_KEY= in one line. Lumi sees by itself whose key it is.',
        'Save the file. Lumi notices it by itself, without a restart.',
      ],
    });
  }
  if (status?.settings_problem) {
    problems.push({
      id: 'settings-file',
      tone: 'warning',
      icon: 'triangle-alert',
      title: 'The settings file has a mistake, so the last good values are used.',
      message: status.settings_problem,
    });
  }
  if (status && status.waiting_for_restart.length > 0) {
    const names = status.waiting_for_restart.map((name) => describeSetting(name).label);
    problems.push({
      id: 'restart',
      tone: 'warning',
      icon: 'rotate-ccw',
      title: 'Restart the backend to apply your changes.',
      message: `Waiting: ${names.join(', ')}.`,
    });
  }

  const [first] = problems;
  const [tone, connectionLabel] = PILLS[connection];
  const isKeyMissing = connection === 'connected' && status?.llm_key_present === false;
  const since = reachableSince === null ? '' : ` · connected since ${formatTime(reachableSince)}`;

  return (
    <AppShell
      title={page?.label ?? 'Lumi'}
      navigation={navigation}
      isReady={isReady}
      search={
        <Button
          variant="secondary"
          icon="search"
          aria-keyshortcuts="Control+K"
          onClick={() => setOpen('palette')}
        >
          <span>Search</span> <kbd>Ctrl K</kbd>
        </Button>
      }
      status={
        <StatusMenu
          tone={isKeyMissing ? 'warning' : tone}
          label={isKeyMissing ? 'LLM key missing' : connectionLabel}
          address={connection === 'connected' && !isKeyMissing ? shortAddress(address) : undefined}
          details={shortAddress(address) + (connection === 'connected' ? since : '')}
          problems={problems}
          isChecking={isChecking}
          onCheck={checkNow}
        />
      }
      cost={
        usage && (
          <Link to="/usage" aria-label={`${showUsd(usage.today.usd)} today. See usage and cost`}>
            {showUsd(usage.today.usd)}
            <span> today</span>
          </Link>
        )
      }
      banner={
        <>
          {safety?.dry_run && (
            <Banner
              problem={{
                id: 'dry-run',
                tone: 'dry',
                icon: 'eye',
                title: 'The dry run is on.',
                message: 'The assistants only show what they would do. Nothing is changed.',
                action: {
                  label: 'Switch off',
                  onClick: () => void updateSettings({ dry_run: false }),
                },
              }}
            />
          )}
          {first && <Banner key={first.id} problem={first} />}
        </>
      }
    >
      <Toaster>
        <DueReminders
          reminders={unseen}
          onSeen={({ id }) => void saveWithRetry(() => markSeen(id))}
        />
        <Suspense>
          {!!safety?.waiting && !showsQuestions && <ApprovalPopup openedAt={openedAt} />}
        </Suspense>
        <Suspense>
          <Outlet />
        </Suspense>
        <Shortcuts screens={NAVIGATION.flat()} open={open} onOpen={setOpen} />
      </Toaster>
    </AppShell>
  );
}
