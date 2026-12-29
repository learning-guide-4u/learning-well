import { useGetCallTextQuery } from '@/api/modelsApi';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import type { ModelCall, SentMessage } from '@/types/models';
import { modelName } from '@/utils/money';
import { toFailure } from '@/utils/saveWithRetry';
import styles from './UsagePage.module.scss';

/** Exactly what one model was sent, and what it gave back. */
export function CallTextDialog({ call, onClose }: { call: ModelCall; onClose: () => void }) {
  const { data, error } = useGetCallTextQuery(call.id);
  return (
    <Dialog title={`What ${modelName(call.model)} was sent`} size="wide" onClose={onClose}>
      <div className={styles.sent}>
        <p>
          This is kept only on this computer. A key is never part of it.
          {data && data.tools.length > 0 && ` Tools it could use: ${data.tools.join(', ')}.`}
        </p>
        {error && <p role="alert">{toFailure(error).message}</p>}
        {data?.sent.map((message, index) => (
          <Part key={index} title={NAMES[message.from]} message={message} />
        ))}
        {data && <Part title="The answer" message={data.received} />}
      </div>
    </Dialog>
  );
}

const NAMES: Record<SentMessage['from'], string> = {
  system: 'Instructions from Lumi',
  human: 'You',
  ai: 'The model',
  tool: 'What a tool returned',
};

function Part({ title, message }: { title: string; message: SentMessage | null }) {
  const actions = message?.actions?.map(
    ({ name, values }) => `Use ${name}: ${JSON.stringify(values, null, 2)}`,
  );
  return (
    <section>
      <h3>{title}</h3>
      <pre tabIndex={0} role="group" aria-label={title}>
        {message ? [message.text, ...(actions ?? [])].filter(Boolean).join('\n') : 'Nothing.'}
      </pre>
    </section>
  );
}
