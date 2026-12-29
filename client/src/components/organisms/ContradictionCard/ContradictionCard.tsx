import { useDecideMutation } from '@/api/documentsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { Contradiction, Side } from '@/types/documents';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './ContradictionCard.module.scss';

const LETTERS = 'ABCD';

interface ContradictionCardProps {
  contradiction: Contradiction;
  canSave: boolean;
  onOpen: (side: Side) => void;
}

/** Documents that disagree, side by side. Lumi never chooses one of them. */
export function ContradictionCard({ contradiction, canSave, onOpen }: ContradictionCardProps) {
  const { id, topic, sides, found_by: foundBy, found_at: foundAt, status, choice } = contradiction;
  const [decide, { isLoading }] = useDecideMutation();
  const toast = useToast();
  const newest = Math.max(...sides.map((side) => Date.parse(side.changed_at)));
  const isOneNewer = sides.some((side) => Date.parse(side.changed_at) !== newest);

  async function save(next: Contradiction['status'], side: number | null) {
    const result = await saveWithRetry(() => decide({ id, status: next, choice: side }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }

  return (
    <article className={styles.card} aria-label={`Contradiction: ${topic}`}>
      <header>
        <Icon name="merge" />
        <h3>{topic}</h3>
        <span>
          Found while {foundBy} · {whenOf(foundAt)}
        </span>
        {status !== 'open' && (
          <Pill tone={status === 'settled' ? 'success' : 'neutral'} dot>
            {status === 'settled' ? `You chose ${LETTERS[choice ?? 0]}` : 'Ignored by you'}
          </Pill>
        )}
      </header>
      <ol>
        {sides.map((side, index) => (
          <li key={side.passage} className={choice === index ? styles.chosen : undefined}>
            <p>
              <strong>
                {LETTERS[index]} · {side.name}
              </strong>
              <span>
                {side.place} · changed {whenOf(side.changed_at)}
                {isOneNewer && Date.parse(side.changed_at) === newest && ' · newest'}
              </span>
            </p>
            <blockquote>{side.quote}</blockquote>
            <Button
              variant="ghost"
              aria-label={`Open the source ${LETTERS[index]}, ${side.name}`}
              onClick={() => onOpen(side)}
            >
              Open the source
            </Button>
          </li>
        ))}
      </ol>
      <p>Lumi does not pick one. It shows them all with their dates. You decide.</p>
      <footer>
        {status === 'open' ? (
          <>
            {sides.map((side, index) => (
              <Button
                key={side.passage}
                variant="secondary"
                disabled={!canSave || isLoading}
                onClick={() => void save('settled', index)}
              >
                Mark {LETTERS[index]} as correct
              </Button>
            ))}
            <Button
              variant="ghost"
              disabled={!canSave || isLoading}
              onClick={() => void save('ignored', null)}
            >
              Ignore
            </Button>
          </>
        ) : (
          <Button
            variant="secondary"
            disabled={!canSave || isLoading}
            onClick={() => void save('open', null)}
          >
            Decide again
          </Button>
        )}
      </footer>
    </article>
  );
}
