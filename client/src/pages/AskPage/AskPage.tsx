import { useRef, useState, type SyntheticEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import {
  useAskMutation,
  useGetContradictionsQuery,
  useGetDocumentsQuery,
  useSaveQuestionMutation,
} from '@/api/documentsApi';
import nothingFound from '@/assets/illustrations/ill-empty-search.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import noFolder from '@/assets/illustrations/ill-no-folder.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Marked } from '@/components/atoms/Marked';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import { ListNotice, ListState } from '@/components/molecules/ListState/ListState';
import { SafeMarkdown } from '@/components/molecules/SafeMarkdown/SafeMarkdown';
import { ContradictionCard } from '@/components/organisms/ContradictionCard/ContradictionCard';
import { PassageDialog } from '@/components/organisms/PassageDialog/PassageDialog';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Answer, DocumentKind, Question, Source } from '@/types/documents';
import { linkToFile } from '@/utils/files';
import { showCount } from '@/utils/money';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './AskPage.module.scss';

const DAY_MS = 86_400_000;
const LONGEST = 2_000;
const KINDS: { value: DocumentKind | ''; label: string }[] = [
  { value: '', label: 'All kinds of files' },
  { value: 'text', label: 'Text and Markdown' },
  { value: 'word', label: 'Word' },
  { value: 'pdf', label: 'PDF' },
  { value: 'table', label: 'Excel and CSV' },
];
const AGES = [
  { value: '', label: 'Changed at any time' },
  { value: '30', label: 'Changed in the last 30 days' },
  { value: '365', label: 'Changed in the last year' },
];

interface Opened {
  key: string;
  marked: string;
}

/** Answers from the user's own files. It always says where they come from, or that it found nothing. */
export default function AskPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data: documents } = useGetDocumentsQuery(undefined, { refetchOnMountOrArgChange: true });
  // The key keeps the last answer while the user looks at another screen.
  const [ask, { data, error, isLoading, reset }] = useAskMutation({
    fixedCacheKey: 'ask',
  });
  const [question, setQuestion] = useState(data?.asked.question ?? '');
  const [kind, setKind] = useState<DocumentKind | ''>(data?.asked.kinds[0] ?? '');
  const [days, setDays] = useState('');
  const running = useRef<ReturnType<typeof ask> | null>(null);
  const [opened, setOpened] = useState<Opened | null>(null);
  // Another screen can open a source by its address.
  const [address] = useSearchParams();
  const navigate = useNavigate();
  const linked = address.get('passage');
  const open = opened ?? (linked ? { key: linked, marked: '' } : null);

  function send(event: SyntheticEvent) {
    event.preventDefault();
    if (!question.trim() || isLoading) return;
    const since = days ? new Date(Date.now() - Number(days) * DAY_MS).toISOString() : null;
    running.current = ask({ question: question.trim(), kinds: kind ? [kind] : [], since });
  }

  function stop() {
    running.current?.abort();
    reset();
  }

  const isEmpty = documents?.folders.length === 0;

  return (
    <div className={styles.page}>
      <p className={styles.lead}>Answers always show where they came from.</p>
      <form className={styles.form} role="search" onSubmit={send}>
        <TextInput
          aria-label="Your question"
          placeholder="Ask about your documents…"
          value={question}
          maxLength={LONGEST}
          autoComplete="off"
          onChange={(event) => setQuestion(event.target.value)}
        />
        <Button type="submit" icon="search" loading={isLoading} disabled={isOffline || isEmpty}>
          Ask
        </Button>
        <div className={styles.filters}>
          <Select
            aria-label="Kind of files"
            options={KINDS}
            value={kind}
            onChange={(event) => setKind(event.target.value as DocumentKind | '')}
          />
          <Select
            aria-label="Age of the files"
            options={AGES}
            value={days}
            onChange={(event) => setDays(event.target.value)}
          />
        </div>
      </form>
      {isLoading ? (
        <div className={styles.card} role="status">
          <p>
            <Icon name="loader" spin /> Reading what fits your question…
          </p>
          <Button variant="secondary" icon="square" onClick={stop}>
            Stop
          </Button>
        </div>
      ) : error ? (
        <ListState isProblem image={errorImage} title="The question was not answered">
          {toFailure(error).title} {toFailure(error).message} Your question is still in the box.
        </ListState>
      ) : data ? (
        <Result key={data.asked.question} {...data} onOpen={setOpened} />
      ) : isEmpty ? (
        <ListState image={noFolder} title="Lumi does not know any document yet">
          Choose a folder on the <Link to="/documents">Documents</Link> screen first. Then ask about
          anything that is in it.
        </ListState>
      ) : (
        <ListState image={nothingFound} title="What would you like to know?">
          For example “Which projects involved Asha and Priya?” or “What is the total budget of
          Alpha?”. Lumi answers only from your documents, and says so if it finds nothing.
        </ListState>
      )}
      {open && (
        <PassageDialog
          passageKey={open.key}
          marked={open.marked}
          onClose={() => {
            setOpened(null);
            if (linked) void navigate('/ask', { replace: true });
          }}
        />
      )}
    </div>
  );
}

interface ResultProps {
  asked: Question;
  answer: Answer;
  onOpen: (opened: Opened) => void;
}

function Result({ asked, answer, onOpen }: ResultProps) {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data: saved } = useGetContradictionsQuery(undefined, {
    skip: answer.contradictions.length === 0,
  });
  const { status, sources, unproven, files, unread } = answer;
  const used = sources.filter(({ number }) => number > 0);
  const others = sources.filter(({ number }) => number === 0);
  const openSource = ({ passage, marked }: Source) => onOpen({ key: passage.key, marked });
  const searched = `Lumi looked in ${showCount(files)} ${files === 1 ? 'file' : 'files'}.`;

  return (
    <div className={styles.columns}>
      <div className={styles.answer}>
        <section className={styles.card} aria-labelledby="question">
          <h2 id="question">{asked.question}</h2>
          <div role="status" className={styles.text}>
            {status === 'not_found' ? (
              <div className={styles.nothing}>
                <img src={nothingFound} alt="" width={120} height={90} />
                <div>
                  <strong>I could not find this in your documents.</strong>
                  <p>
                    {answer.missing || searched}
                    {(asked.kinds.length > 0 || asked.since) &&
                      ' It searched only the kind and age of files that you chose.'}{' '}
                    Lumi does not guess. Try other words, or{' '}
                    <Link to="/documents">add the folder</Link> that holds the answer.
                  </p>
                </div>
              </div>
            ) : status === 'passages' ? (
              <p>
                <strong>No model could write an answer.</strong> {answer.problem} These passages fit
                your question best.
              </p>
            ) : (
              <SafeMarkdown
                text={answer.text}
                showSource={(number) => {
                  const source = used.find((item) => item.number === number);
                  return (
                    source && (
                      <button
                        type="button"
                        className={styles.cite}
                        aria-label={`Open source ${number}, ${source.passage.name}`}
                        onClick={() => openSource(source)}
                      >
                        {number}
                      </button>
                    )
                  );
                }}
              />
            )}
          </div>
          {answer.guarded.map((text) => (
            <ListNotice key={text} icon="shield-alert">
              {text} <Link to="/audit?decision=blocked">See the audit log</Link>
            </ListNotice>
          ))}
          {status === 'partly' && (
            <ListNotice icon="triangle-alert">
              This is only a part of the answer. {answer.missing}
            </ListNotice>
          )}
          {unproven.length > 0 && (
            <ListNotice icon="triangle-alert">
              Check {unproven.join(', ')} yourself. No source contains{' '}
              {unproven.length === 1 ? 'this number' : 'these numbers'} in this form.
            </ListNotice>
          )}
          {answer.ranking && <p className={styles.small}>{answer.ranking}</p>}
          {unread > 0 && (
            <p className={styles.small}>
              {showCount(unread)} {unread === 1 ? 'file' : 'files'} could not be read, so the answer
              may miss something. <Link to="/documents">See which</Link>
            </p>
          )}
          <SaveQuestion asked={asked} answer={answer} canSave={!isOffline} />
        </section>
        {status !== 'not_found' && answer.contradictions.length > 0 && (
          <section className={styles.answer} aria-labelledby="disagree">
            <h2 id="disagree">
              <Pill tone="warning" dot>
                Contradiction found
              </Pill>{' '}
              Your documents disagree
            </h2>
            {answer.contradictions.map((item) => (
              <ContradictionCard
                key={item.id}
                contradiction={saved?.find(({ id }) => id === item.id) ?? item}
                canSave={!isOffline}
                onOpen={(side) => onOpen({ key: side.passage, marked: side.quote })}
              />
            ))}
          </section>
        )}
      </div>
      {sources.length > 0 && (
        <aside className={styles.answer} aria-label="Sources">
          <Sources
            title={
              status === 'passages'
                ? `Best passages · ${sources.length}`
                : status === 'not_found'
                  ? 'The closest passages'
                  : `Sources · ${used.length} used`
            }
            sources={used.length > 0 ? used : others}
            onOpen={openSource}
          />
          {used.length > 0 && others.length > 0 && (
            <details>
              <summary>Also found, but not used ({others.length})</summary>
              <Sources sources={others} onOpen={openSource} />
            </details>
          )}
          <p className={styles.small}>Only files inside your allowed folders can appear here.</p>
        </aside>
      )}
    </div>
  );
}

interface SourcesProps {
  title?: string;
  sources: Source[];
  onOpen: (source: Source) => void;
}

function Sources({ title, sources, onOpen }: SourcesProps) {
  return (
    <>
      {title && <h2>{title}</h2>}
      <ol className={styles.sources}>
        {sources.map((source) => {
          const { number, passage, quote, why, copies } = source;
          return (
            <li key={passage.key}>
              <p>
                {number > 0 && <span className={styles.number}>{number}</span>}
                <strong>{passage.name}</strong>
              </p>
              <p className={styles.small}>
                {[passage.folder, passage.place].filter(Boolean).join(' · ')} · changed{' '}
                {whenOf(passage.changed_at)}
              </p>
              <blockquote>
                <Marked parts={quote} />
              </blockquote>
              {why && <p className={styles.small}>{why}</p>}
              {copies.length > 0 && (
                <p className={styles.small}>The same text is in {copies.join(', ')}.</p>
              )}
              <div>
                <Button
                  variant="secondary"
                  aria-label={`Open the passage in ${passage.name}, ${passage.place}`}
                  onClick={() => onOpen(source)}
                >
                  Open the passage
                </Button>
                <Link to={linkToFile(passage.path)} aria-label={`Open the file ${passage.name}`}>
                  Open the file
                </Link>
              </div>
            </li>
          );
        })}
      </ol>
    </>
  );
}

interface SaveQuestionProps {
  asked: Question;
  answer: Answer;
  canSave: boolean;
}

/** A good question can become part of the set that measures the search. */
function SaveQuestion({ asked, answer, canSave }: SaveQuestionProps) {
  const [id] = useState(() => crypto.randomUUID());
  const [isSaved, setIsSaved] = useState(false);
  const [saveQuestion, { isLoading }] = useSaveQuestionMutation();
  const toast = useToast();
  const isNothing = answer.status === 'not_found';
  const file = isNothing ? '' : (answer.sources[0]?.passage.name ?? '');
  if (!isNothing && !file) return null;

  async function save() {
    const body = { id, question: asked.question, file, text: '' };
    const result = await saveWithRetry(() => saveQuestion(body));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
    else setIsSaved(true);
  }

  if (isSaved) {
    return (
      <p className={styles.small} role="status">
        Added to <Link to="/quality">your question set</Link>
        {file ? `, with ${file} as the right file.` : ', as one that has no answer.'}
      </p>
    );
  }
  return (
    <Button
      variant="ghost"
      icon="badge-check"
      loading={isLoading}
      disabled={!canSave}
      onClick={() => void save()}
    >
      {isNothing ? 'Right, there is no answer. Add to my question set' : 'Add to my question set'}
    </Button>
  );
}
