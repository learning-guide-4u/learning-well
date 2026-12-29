import { Pill } from '@/components/atoms/Pill/Pill';
import type { ModelCall } from '@/types/models';
import { exactUsd, modelName, showCount, showSeconds } from '@/utils/money';
import styles from './CallList.module.scss';

const isFailed = ({ result }: ModelCall) => result !== 'ok' && result !== 'stopped';

interface CallListProps {
  /** Every try for one answer, the oldest first. */
  calls: ModelCall[];
  /** The exact sum, as the backend has added it up. Without it, it is not shown. */
  usd?: string;
  onOpen: (call: ModelCall) => void;
}

/** What Lumi did for one answer: which models it asked, what went wrong, and what each try cost. */
export function CallList({ calls, usd, onOpen }: CallListProps) {
  const failed = calls.find(isFailed);
  const last = calls.at(-1);
  const wasReplaced = failed && last && last.model !== failed.model;
  const waited = calls.reduce((sum, { ms }) => sum + ms, 0);
  return (
    <div className={styles.box}>
      <ol>
        {calls.map((call, index) => (
          <li key={call.id}>
            <Pill tone={isFailed(call) ? 'error' : 'success'} dot>
              Try {index + 1}
            </Pill>
            <p>
              <strong>{modelName(call.model)}</strong> · {describe(call)}
              <small>
                {showCount(call.input_tokens)} tokens read
                {call.cached_tokens > 0 &&
                  ` (${showCount(call.cached_tokens)} at a lower price)`} ·{' '}
                {showCount(call.output_tokens)} written · {exactUsd(call.usd)}
                {call.is_estimate && ' (estimated)'}
              </small>
            </p>
            <button
              type="button"
              aria-label={`What was sent in try ${index + 1}`}
              onClick={() => onOpen(call)}
            >
              What was sent
            </button>
          </li>
        ))}
      </ol>
      <p>
        {usd !== undefined && <strong>Together {exactUsd(usd)}. </strong>}
        {wasReplaced && `Another model was asked, because of this: ${failed.detail}. `}
        {calls.length > 1 && `Time with the models: ${showSeconds(waited)}.`}
      </p>
    </div>
  );
}

function describe(call: ModelCall): string {
  const what = call.purpose === 'shorten' ? 'summed up older messages' : 'answered';
  if (call.result === 'ok') return `${what} in ${showSeconds(call.ms)}`;
  if (call.result === 'stopped') return `stopped after ${showSeconds(call.ms)}`;
  return `${call.detail} (after ${showSeconds(call.ms)})`;
}
