import { useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import {
  useCheckPlaceQuery,
  useGetRulesQuery,
  useSaveRulesMutation,
  useTestRulesMutation,
} from '@/api/safetyApi';
import { useGetFoldersQuery } from '@/api/lumiApi';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSettled } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Rule, RuleAction, Rules, Verdict } from '@/types/safety';
import { ACTIONS, CHOICES } from '@/utils/safety';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './RulesPage.module.scss';

const hasPlace = (action: RuleAction) => action !== 'spend' && action !== 'reveal';
const actionOf = ({ action, usd }: Rule) =>
  action === 'spend' ? `Spend more than $${usd} in a day` : ACTIONS[action];

/** Without the name, which the backend works out from the number. */
const plain = ({ number, who, action, where, usd, decision }: Rule): Rule => ({
  number,
  who,
  action,
  where,
  usd,
  decision,
});

/** Who may do what, where, and what Lumi does then. */
export default function RulesPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, refetch } = useGetRulesQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  const [edited, setEdited] = useState<Rule | null>(null);
  const [saveRules, { isLoading: isRemoving }] = useSaveRulesMutation();
  const toast = useToast();

  if (showSkeleton) return <ListSkeleton label="Loading the rules…" />;
  if (!data) {
    return error ? (
      <NotLoaded title="Could not load the rules" error={error} onRetry={refetch} />
    ) : null;
  }

  const { rules, who, areas, locked } = data;
  const canSave = !isOffline && !locked;
  const placeOf = ({ where, action }: Rule) =>
    action === 'spend'
      ? 'models'
      : action === 'reveal'
        ? 'your screen'
        : where === '*'
          ? 'anything'
          : (areas[where] ?? where);

  async function save(changed: Rule[], text: string) {
    const result = await saveWithRetry(() => saveRules(changed.map(plain)));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not saved. ${result.failure.message}` });
      return;
    }
    toast({ text, action: { label: 'Undo', onClick: () => void save(rules, 'The old rules are back') } }); // prettier-ignore
  }

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>What each assistant may do. Rules are settings, not code.</p>
        <Button
          icon="plus"
          disabled={!canSave}
          data-shortcut="n"
          onClick={() =>
            setEdited({
              number: data.next_number,
              who: 'all',
              action: 'read_write',
              where: '*',
              usd: null,
              decision: 'ask',
            })
          }
        >
          Add rule
        </Button>
      </div>
      {locked && (
        <ListNotice icon="lock">
          The rules are fixed by LUMI_RULES in the environment. Change them there.
        </ListNotice>
      )}
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">These rules may be out of date. Lumi tries again.</ListNotice>
      )}
      <div className={styles.table}>
        <table>
          <caption className="visually-hidden">Rules</caption>
          <thead>
            <tr>
              <th scope="col">Rule</th>
              <th scope="col">Who</th>
              <th scope="col">Action</th>
              <th scope="col">Where</th>
              <th scope="col">Decision</th>
              <th scope="col">
                <span className="visually-hidden">Change</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rules.map((rule) => {
              const [tone, label] = CHOICES[rule.decision];
              return (
                <tr key={rule.number}>
                  <th scope="row">{rule.name}</th>
                  <td data-label="Who">
                    {rule.action === 'reveal' ? 'You' : (who[rule.who] ?? rule.who)}
                  </td>
                  <td data-label="Action">{actionOf(rule)}</td>
                  <td data-label="Where">{placeOf(rule)}</td>
                  <td>
                    <Pill tone={tone} dot>
                      {label}
                    </Pill>
                  </td>
                  <td>
                    <Button
                      variant="ghost"
                      icon="pencil"
                      aria-label={`Edit ${rule.name}`}
                      disabled={!canSave}
                      onClick={() => setEdited(rule)}
                    />
                    <Button
                      variant="ghost"
                      icon="trash-2"
                      aria-label={`Remove ${rule.name}`}
                      disabled={!canSave || isRemoving}
                      onClick={() =>
                        void save(
                          rules.filter((other) => other !== rule),
                          `${rule.name} is removed`,
                        )
                      }
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Facts data={data} />
      <details className={styles.help}>
        <summary>How Lumi chooses between rules</summary>
        <ol>
          <li>If one rule blocks it, it is blocked.</li>
          <li>“Only here” blocks every other place for that kind of action.</li>
          <li>Otherwise the more exact rule wins: one assistant before all, a folder before *.</li>
          <li>If no rule fits, Lumi asks you.</li>
        </ol>
        <p>
          Lumi also asks when an assistant wants to change something after it has read files or text
          with hidden orders. No rule can switch that off.
        </p>
      </details>
      {edited && <RuleDialog rule={edited} data={data} onClose={() => setEdited(null)} />}
    </div>
  );
}

function Facts({ data }: { data: Rules }) {
  const { data: folders = [] } = useGetFoldersQuery();
  const limits = data.rules.filter(({ action, who }) => action === 'spend' && who === 'all');
  const lowest = Math.min(...limits.map(({ usd }) => Number(usd)));
  const writable = folders.filter((folder) => folder.can_write).length;
  return (
    <dl className={styles.facts}>
      <div>
        <dt>Daily spend limit</dt>
        <dd>{limits.length ? `$${lowest.toFixed(2)} per assistant` : 'None'}</dd>
      </div>
      <div>
        <dt>Folders (all assistants)</dt>
        <dd>
          {folders.length
            ? `${writable} read and write · ${folders.length - writable} read only`
            : 'None allowed'}{' '}
          · <Link to="/files">Change</Link>
        </dd>
      </div>
      <div>
        <dt>Last change</dt>
        <dd>{data.changed_at ? whenOf(data.changed_at) : 'Never'}</dd>
      </div>
    </dl>
  );
}

function RuleDialog({ rule, data, onClose }: { rule: Rule; data: Rules; onClose: () => void }) {
  const { rules, who, areas, folders } = data;
  const isNew = !rules.some(({ number }) => number === rule.number);
  const [draft, setDraft] = useState<Rule>(rule);
  const [saveRules, { isLoading }] = useSaveRulesMutation();
  const [failure, setFailure] = useState('');
  const toast = useToast();
  const change = (values: Partial<Rule>) => setDraft((old) => ({ ...old, ...values }));

  const { action, where, usd, decision } = draft;
  const settled = useSettled(where, 300);
  const { currentData: wrongPlace } = useCheckPlaceQuery(settled, { skip: !hasPlace(action) });
  const placeProblem =
    (hasPlace(action) && settled === where && wrongPlace && `${wrongPlace}.`) ||
    (decision === 'only' && where.trim() === '*' && 'Choose a place, such as a folder.') ||
    undefined;
  const usdProblem =
    action === 'spend' && !/^\d{1,4}(\.\d{1,2})?$/.test(usd ?? '')
      ? 'Enter an amount such as 2 or 0.50.'
      : undefined;
  const changed = [...rules.filter(({ number }) => number !== rule.number), draft].map(plain);

  function changeAction(next: RuleAction) {
    change({
      action: next,
      usd: next === 'spend' ? (usd ?? '2.00') : null,
      where: hasPlace(next) ? where : '*',
      decision: !hasPlace(next) && decision === 'only' ? 'ask' : decision,
    });
  }

  async function save(event: SyntheticEvent) {
    event.preventDefault();
    if (placeProblem || usdProblem || isLoading) return;
    changed.sort((one, other) => one.number - other.number);
    const result = await saveWithRetry(() => saveRules(changed));
    if ('failure' in result) {
      const { message, fields } = result.failure;
      setFailure([message, ...fields.map((field) => field.message)].join(' '));
      return;
    }
    toast({ text: `R${rule.number} is saved. It counts from now on.` });
    onClose();
  }

  return (
    <Dialog
      title={isNew ? `New rule R${rule.number}` : `Edit rule R${rule.number}`}
      size="side"
      onClose={onClose}
    >
      <form className={styles.form} noValidate onSubmit={(event) => void save(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure}
          </Notice>
        )}
        <FormField label="Who">
          {(control) => (
            <Select
              {...control}
              data-autofocus
              options={Object.entries(who).map(([value, label]) => ({ value, label }))}
              value={draft.who}
              onChange={(event) => change({ who: event.target.value })}
            />
          )}
        </FormField>
        <FormField label="Action">
          {(control) => (
            <Select
              {...control}
              options={Object.entries(ACTIONS).map(([value, label]) => ({ value, label }))}
              value={action}
              onChange={(event) => changeAction(event.target.value as RuleAction)}
            />
          )}
        </FormField>
        {hasPlace(action) && (
          <>
            <FormField
              label="Where"
              isPath
              list="places"
              value={where}
              error={placeProblem}
              help={`* means anything. Or a folder such as D:\\Work\\*, or: ${Object.keys(areas).join(', ')}.`}
              onChange={(event) => change({ where: event.target.value })}
            />
            <datalist id="places">
              {['*', ...Object.keys(areas), ...folders].map((place) => (
                <option key={place} value={place} />
              ))}
            </datalist>
          </>
        )}
        {action === 'spend' && (
          <FormField
            label="Dollars in a day, for each assistant"
            inputMode="decimal"
            value={usd ?? ''}
            error={usdProblem}
            onChange={(event) => change({ usd: event.target.value.trim() })}
          />
        )}
        <FormField
          label="Decision"
          help={
            decision === 'only'
              ? 'This action is allowed here, and blocked everywhere else.'
              : undefined
          }
        >
          {(control) => (
            <Select
              {...control}
              options={Object.entries(CHOICES)
                .filter(([value]) => value !== 'only' || hasPlace(action))
                .map(([value, [, label]]) => ({ value, label }))}
              value={decision}
              onChange={(event) => change({ decision: event.target.value as Rule['decision'] })}
            />
          )}
        </FormField>
        <TestBox
          rules={changed}
          data={data}
          first={draft}
          isBlocked={Boolean(placeProblem ?? usdProblem)}
        />
        <div className={styles.actions}>
          <Button type="submit" loading={isLoading} disabled={Boolean(placeProblem ?? usdProblem)}>
            Save rule
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

interface TestBoxProps {
  /** With the change that is not saved yet. */
  rules: Rule[];
  data: Rules;
  first: Rule;
  isBlocked: boolean;
}

const DEEDS = ['read', 'write', 'delete', 'send', 'use', 'spend', 'reveal'] as const;

/** Tries the rules on an action that nobody carries out. */
function TestBox({ rules, data, first, isBlocked }: TestBoxProps) {
  const [who, setWho] = useState(first.who === 'all' ? 'tasks' : first.who);
  const [deed, setDeed] = useState<string>(DEEDS.find((one) => one === first.action) ?? 'write');
  const [place, setPlace] = useState('');
  const [test, { isLoading }] = useTestRulesMutation();
  const [result, setResult] = useState<(Verdict & { for: string }) | null>(null);
  const [problem, setProblem] = useState('');
  const places: Record<string, string> = { send: 'people', use: 'tools' };
  const usual = first.where !== '*' ? first.where : (places[deed] ?? 'tasks');
  const asked = JSON.stringify([rules, who, deed, place]);

  async function run() {
    const answer = await test({ who, action: deed, place: place.trim() || usual, rules });
    setProblem(answer.error ? toFailure(answer.error).message : '');
    setResult(answer.data ? { ...answer.data, for: asked } : null);
  }

  const [tone, label] = CHOICES[result?.decision ?? 'ask'];
  return (
    <fieldset className={styles.test}>
      <legend>Test this rule</legend>
      <p>A sample action. Nothing is done and nothing is saved.</p>
      <FormField label="Assistant">
        {(control) => (
          <Select
            {...control}
            options={Object.entries(data.who)
              .filter(([value]) => value !== 'all')
              .map(([value, text]) => ({ value, label: text }))}
            value={who}
            onChange={(event) => setWho(event.target.value)}
          />
        )}
      </FormField>
      <FormField label="Wants to">
        {(control) => (
          <Select
            {...control}
            options={DEEDS.map((value) => ({ value, label: ACTIONS[value] }))}
            value={deed}
            onChange={(event) => setDeed(event.target.value)}
          />
        )}
      </FormField>
      {deed !== 'spend' && deed !== 'reveal' && (
        <FormField
          label="In this place"
          isPath
          list="places"
          placeholder={usual}
          value={place}
          onChange={(event) => setPlace(event.target.value)}
        />
      )}
      <Button
        variant="secondary"
        icon="play"
        loading={isLoading}
        disabled={isBlocked}
        onClick={() => void run()}
      >
        Run test
      </Button>
      <div role="status">
        {problem}
        {result && result.for === asked && (
          <>
            <Pill tone={tone} dot>
              Result: {label} ({result.rule})
            </Pill>
            <p>{result.why}</p>
          </>
        )}
      </div>
    </fieldset>
  );
}
