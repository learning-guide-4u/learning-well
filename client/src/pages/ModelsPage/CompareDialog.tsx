import { useEffect, useRef, useState } from 'react';
import { lumiApi } from '@/api/lumiApi';
import { compareModels } from '@/api/modelsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { SafeMarkdown } from '@/components/molecules/SafeMarkdown/SafeMarkdown';
import { useAppDispatch } from '@/store/store';
import type { ComparedAnswer, Model } from '@/types/models';
import { modelName, showCount, showSeconds, showUsd } from '@/utils/money';
import styles from './ModelsPage.module.scss';

/** Asks two models the same question and shows both answers side by side. */
export function CompareDialog({ models, onClose }: { models: Model[]; onClose: () => void }) {
  const dispatch = useAppDispatch();
  const [question, setQuestion] = useState('');
  const [chosen, setChosen] = useState(() => models.slice(0, 2).map(({ id }) => id));
  const [asked, setAsked] = useState<string[]>([]);
  const [answers, setAnswers] = useState<ComparedAnswer[]>([]);
  const [problem, setProblem] = useState('');
  const [isBusy, setIsBusy] = useState(false);
  const stop = useRef<AbortController>(null);
  useEffect(() => () => stop.current?.abort(), []); // Closing it saves the money for the rest.
  const canAsk = question.trim() !== '' && chosen[0] !== chosen[1];

  async function ask() {
    if (!canAsk || isBusy) return;
    const controller = new AbortController();
    stop.current = controller;
    setAsked(chosen);
    setAnswers([]);
    setProblem('');
    setIsBusy(true);
    const result = await compareModels({ question, models: chosen }, controller.signal, (answer) =>
      setAnswers((others) => [...others, answer]),
    );
    if (controller.signal.aborted) return;
    if ('failure' in result) setProblem(`${result.failure.title} ${result.failure.message}`);
    setIsBusy(false);
    dispatch(lumiApi.util.invalidateTags(['Usage']));
  }

  return (
    <Dialog title="Compare two models" size="wide" onClose={onClose}>
      <form
        className={styles.form}
        onSubmit={(event) => {
          event.preventDefault();
          void ask();
        }}
      >
        <FormField label="Question" help="Both get only this text. They do not see your data.">
          {(control) => (
            <textarea
              {...control}
              data-autofocus
              rows={3}
              maxLength={20_000}
              value={question}
              onChange={({ target }) => setQuestion(target.value)}
            />
          )}
        </FormField>
        <div className={styles.pair}>
          {chosen.map((id, side) => (
            <Select
              key={side}
              aria-label={side ? 'Second model' : 'First model'}
              value={id}
              options={models.map((model) => ({ value: model.id, label: model.name }))}
              onChange={({ target }) =>
                setChosen(chosen.map((other, at) => (at === side ? target.value : other)))
              }
            />
          ))}
        </div>
        <div className={styles.actions}>
          <span />
          <Button type="submit" icon="send" disabled={!canAsk} loading={isBusy}>
            Ask both
          </Button>
        </div>
      </form>
      {problem && <p role="alert">{problem}</p>}
      <div className={styles.pair}>
        {asked.map((id) => {
          const answer = answers.find(({ model }) => model === id);
          return (
            <section
              key={id}
              className={styles.answer}
              aria-label={modelName(id)}
              aria-live="polite"
            >
              <h3>{modelName(id)}</h3>
              {answer ? (
                <>
                  <p>
                    {showSeconds(answer.ms)} · {showCount(answer.tokens)} tokens ·{' '}
                    {showUsd(answer.usd)}
                  </p>
                  {answer.problem ? <p>{answer.problem}</p> : <SafeMarkdown text={answer.text} />}
                </>
              ) : (
                isBusy && (
                  <p>
                    <Icon name="loader" size={14} spin /> It is writing…
                  </p>
                )
              )}
            </section>
          );
        })}
      </div>
    </Dialog>
  );
}
