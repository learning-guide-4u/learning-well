import { useState } from 'react';
import {
  useGetHealthQuery,
  useGetSettingsQuery,
  useGetStatusQuery,
  useUpdateSettingsMutation,
} from '@/api/lumiApi';
import { Button } from '@/components/atoms/Button/Button';
import { Card } from '@/components/atoms/Card/Card';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Notice } from '@/components/molecules/Notice/Notice';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { SettingsTable } from '@/components/organisms/SettingsTable/SettingsTable';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { disconnect, useAppDispatch, useAppSelector } from '@/store/store';
import type { SettingsChanges } from '@/types/api';
import { shortAddress } from '@/utils/connection';
import { formatTime } from '@/utils/formatTime';
import { loadTheme, saveTheme, THEMES } from '@/utils/theme';
import styles from './SettingsPage.module.scss';

export default function SettingsPage() {
  const { data: settings, error, isLoading, refetch } = useGetSettingsQuery();
  const [updateSettings] = useUpdateSettingsMutation();
  const connection = useAppSelector(selectConnectionStatus);
  const showSkeleton = useSkeleton(isLoading);

  async function handleSave(changes: SettingsChanges) {
    const { error: failure } = await updateSettings(changes);
    return failure && 'kind' in failure ? failure : null;
  }

  return (
    <div className={styles.page}>
      <div>
        {showSkeleton && (
          <div role="status" className={styles.skeleton}>
            <span className="visually-hidden">Loading settings…</span>
            {[1, 2, 3, 4, 5].map((row) => (
              <div key={row}>
                <span />
                <span />
                <span />
              </div>
            ))}
          </div>
        )}
        {!showSkeleton && settings && (
          <SettingsTable
            settings={settings}
            canSave={connection !== 'unreachable'}
            onSave={handleSave}
          />
        )}
        {!showSkeleton && !settings && error && 'kind' in error && (
          <div className={styles.error}>
            <Notice tone="error" icon="triangle-alert" title="Could not load settings.">
              {error.title} {error.message} Nothing was changed.
            </Notice>
            <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
              Try again
            </Button>
          </div>
        )}
      </div>
      <aside className={styles.side}>
        <ConnectionCard />
        <AppearanceCard />
        <Card title="Which value wins">
          <ol>
            <li>Command line</li>
            <li>Environment or .env file</li>
            <li>Settings file</li>
            <li>Built-in default</li>
          </ol>
        </Card>
      </aside>
    </div>
  );
}

function ConnectionCard() {
  const dispatch = useAppDispatch();
  const { address, reachableSince, refusal } = useAppSelector((state) => state.connection);
  const isConnected = useAppSelector(selectConnectionStatus) === 'connected';
  const health = useGetHealthQuery();
  const status = useGetStatusQuery();
  const [result, setResult] = useState('');
  const [isTesting, setIsTesting] = useState(false);

  async function test() {
    setIsTesting(true);
    setResult('');
    const answers = await Promise.all([health.refetch(), status.refetch()]);
    const failure = answers.find(({ isError }) => isError)?.error;
    setResult(failure && 'kind' in failure ? failure.title : 'The connection works.');
    setIsTesting(false);
  }

  return (
    <Card title="Connection">
      <p>
        {shortAddress(address)}
        {isConnected &&
          reachableSince !== null &&
          ` · connected since ${formatTime(reachableSince)}`}
      </p>
      {status.data && !status.isError && (
        <Pill tone="success" dot>
          Token accepted
        </Pill>
      )}
      {refusal && (
        <Pill tone="warning" dot>
          {refusal === 'session_expired' ? 'Session ended' : 'Token rejected'}
        </Pill>
      )}
      <Button variant="secondary" icon="plug" loading={isTesting} onClick={() => void test()}>
        Test connection
      </Button>
      <p role="status">{result}</p>
      <Button variant="secondary" onClick={() => dispatch(disconnect())}>
        Forget this token
      </Button>
    </Card>
  );
}

function AppearanceCard() {
  const [theme, setTheme] = useState(loadTheme);
  return (
    <Card title="Appearance">
      <SegmentedControl
        label="Appearance"
        options={THEMES}
        value={theme}
        onChange={(chosen) => {
          setTheme(chosen);
          saveTheme(chosen);
        }}
      />
    </Card>
  );
}
