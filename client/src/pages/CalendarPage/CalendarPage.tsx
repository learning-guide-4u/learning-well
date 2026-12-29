import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { useGetCalendarQuery, useGetProjectsQuery, useGetShiftQuery } from '@/api/lumiApi';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListState } from '@/components/molecules/ListState/ListState';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { CalendarGrid, type EventColour } from '@/components/organisms/CalendarGrid/CalendarGrid';
import { EventForm, type EventBase } from '@/components/organisms/EventForm/EventForm';
import { ScopeDialog } from '@/components/organisms/EventForm/ScopeDialog';
import { DeleteDialog } from '@/components/organisms/ProjectsDialog/ProjectsDialog';
import { EventDetails } from '@/components/organisms/EventDetails/EventDetails';
import { useMedia, useNow } from '@/hooks/useBrowser';
import { useEvents } from '@/hooks/useEvents';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { CalendarItem, Project } from '@/types/api';
import {
  daysOf,
  placeOf,
  regionalWeekStart,
  turnPage,
  VIEWS,
  type CalendarView,
} from '@/utils/calendar';
import { addDays, localZone, showDay, today, wallClock } from '@/utils/dates';
import { formatTime } from '@/utils/formatTime';
import { toFailure } from '@/utils/saveWithRetry';
import styles from './CalendarPage.module.scss';

/** How often to look for changes made elsewhere. Each look is recorded, so it is not more often. */
const LOOK_EVERY_MS = 60_000;
const WEEK_START = 'lumi.week-start';
const PROJECT_COLOURS: EventColour[] = ['teal', 'violet', 'blue', 'green'];
/** The backend knows the days from 1900 to 2199. A month also shows some days around it. */
const [FIRST_DAY, LAST_DAY] = ['1900-02-01', '2199-11-30'];

export default function CalendarPage() {
  const isWide = useMedia('(min-width: 1280px)');
  const isPhone = useMedia('(max-width: 767px)');
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [{ view, day, event: openId, at, edit }, setAddress] = useAddress(isPhone ? 'day' : 'week');
  const [firstWeekday, setFirstWeekday] = useState(loadWeekStart);
  const now = useNow();
  const zone = localZone();
  const days = daysOf(view, day, firstWeekday);
  const range = { first: days[0] ?? day, last: days.at(-1) ?? day, zone };

  const { currentData, error, isFetching, fulfilledTimeStamp, refetch } = useGetCalendarQuery(
    range,
    {
      pollingInterval: LOOK_EVERY_MS,
      skipPollingIfUnfocused: true,
      refetchOnFocus: true,
      refetchOnMountOrArgChange: true,
    },
  );
  const { items = [], events = [] } = currentData ?? {};
  const eventOf = new Map(events.map((event) => [event.id, event]));
  const openItem =
    items.find((item) => item.event_id === openId && item.day === at) ??
    // A link from a chat names the day it is shown on, which differs if one time was moved.
    items.find((item) => item.event_id === openId && at === day);
  const openEvent = openItem && eventOf.get(openItem.event_id);
  const base = openItem && openEvent ? { item: openItem, event: openEvent } : null;
  const isNew = openId === 'new';
  const calendar = useEvents();
  const { question, changeNow } = calendar;

  const { data: projects = [] } = useGetProjectsQuery();
  // By age, so that a new project does not change the colours of the others.
  const byAge = projects.toSorted((a, b) => a.created_at.localeCompare(b.created_at));
  const colours = new Map(
    byAge.map(({ id }, index) => [id, PROJECT_COLOURS[index % PROJECT_COLOURS.length]]),
  );
  const colourOfProject = (id: string | null | undefined): EventColour =>
    (id && colours.get(id)) || 'amber';
  const shownProjects = byAge.filter(({ id }) => events.some((event) => event.project_id === id));

  const title = titleOf(view, day, range.first, range.last);
  const clashing = items.filter(({ clashes }) => clashes.length > 0).length;
  const summary = [
    items.length === 0 ? 'No events here' : `${items.length} event${items.length > 1 ? 's' : ''}`,
    clashing > 0 && `${clashing} with a clash`,
  ];

  return (
    <div className={isWide && (base || isNew) ? styles.split : styles.alone}>
      <div className={styles.calendar}>
        <div className={styles.bar}>
          <h2>{title}</h2>
          <Pill dot tone="success">
            Shown in {placeOf(zone)} time
          </Pill>
          <SegmentedControl
            label="View"
            options={VIEWS}
            value={view}
            onChange={(next) => setAddress({ view: next })}
          />
          <div className={styles.pages}>
            <Button
              variant="secondary"
              aria-label={`Previous ${view}`}
              onClick={() => setAddress({ day: turnPage(view, day, -1) })}
            >
              <Icon name="chevron-left" />
            </Button>
            <Button variant="secondary" onClick={() => setAddress({ day: today() })}>
              Today
            </Button>
            <Button
              variant="secondary"
              aria-label={`Next ${view}`}
              onClick={() => setAddress({ day: turnPage(view, day, 1) })}
            >
              <Icon name="chevron-right" />
            </Button>
          </div>
          <Button icon="plus" data-shortcut="n" onClick={() => setAddress({ event: 'new' })}>
            New event
          </Button>
        </div>
        {currentData && (isOffline || error) && (
          <ListNotice
            icon={isOffline ? 'wifi-off' : 'refresh-cw'}
            onRefresh={isOffline ? undefined : () => void refetch()}
          >
            {isOffline
              ? `Showing the calendar from ${formatTime(fulfilledTimeStamp ?? 0)}.`
              : 'The calendar could not be updated.'}
          </ListNotice>
        )}
        {!currentData && error && !isFetching ? (
          <ListState
            isProblem
            image={errorImage}
            title="Could not load the calendar"
            action={
              <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
                Try again
              </Button>
            }
          >
            {toFailure(error).title} {toFailure(error).message} Nothing was changed.
          </ListState>
        ) : (
          <CalendarGrid
            label={title}
            view={view}
            days={days}
            day={day}
            now={now}
            zone={zone}
            firstWeekday={firstWeekday}
            items={items}
            isLoading={!currentData}
            canMove={!isOffline}
            openItem={openItem}
            isRepeating={(item) => Boolean(eventOf.get(item.event_id)?.repeat)}
            colourOf={(item) => colourOfProject(eventOf.get(item.event_id)?.project_id)}
            onDay={(next) => setAddress({ day: next })}
            onOpenDay={(next) => setAddress({ day: next, view: 'day' })}
            onOpen={(item) => setAddress({ event: item.event_id, at: item.day, edit: '' })}
            onMove={async (item, times) => {
              const event = eventOf.get(item.event_id);
              if (!event) return false;
              const change = { event, day: item.day, action: 'change', changes: times } as const;
              return (await changeNow(change)) !== null;
            }}
          />
        )}
        <div className={styles.bottom}>
          <p role="status">
            {currentData ? summary.filter(Boolean).join(' · ') : !error && 'Loading…'}
          </p>
          <ul aria-label="Colours" className={styles.legend}>
            {shownProjects.map((project) => (
              <li key={project.id} data-colour={colourOfProject(project.id)}>
                {project.title}
              </li>
            ))}
            <li data-colour="amber">Personal</li>
            <li data-colour="clash">Clash</li>
          </ul>
          <label>
            Week starts on{' '}
            <Select
              value={firstWeekday}
              options={WEEKDAYS}
              onChange={(change) => {
                setFirstWeekday(Number(change.target.value));
                localStorage.setItem(WEEK_START, change.target.value);
              }}
            />
          </label>
        </div>
      </div>
      {(base || isNew) && (
        <EventPanel
          key={isNew ? 'new' : `${openId} ${at}`}
          base={isNew ? null : base}
          isEditing={isNew || Boolean(edit)}
          day={day}
          projects={projects}
          clashes={openItem?.clashes.flatMap((position) => items[position] ?? []) ?? []}
          zone={zone}
          isModal={!isWide}
          canSave={!isOffline}
          calendar={calendar}
          onEdit={(isOn) => setAddress({ edit: isOn ? 'yes' : '' })}
          onOpen={(id, startDay, itemDay) =>
            setAddress({ ...(startDay && { day: startDay }), event: id, at: itemDay, edit: '' })
          }
          onClose={() => setAddress({ event: '', at: '', edit: '' })}
        />
      )}
      {question && (
        <ScopeDialog
          change={question.change}
          onPreview={calendar.preview}
          onAnswer={question.answer}
        />
      )}
    </div>
  );
}

interface EventPanelProps {
  /** Null for a new event. */
  base: EventBase | null;
  isEditing: boolean;
  day: string;
  projects: Project[];
  clashes: CalendarItem[];
  zone: string;
  isModal: boolean;
  canSave: boolean;
  calendar: ReturnType<typeof useEvents>;
  onEdit: (isOn: boolean) => void;
  /** Shows a time of an event. With a start day, the calendar goes there. */
  onOpen: (id: string, startDay: string | null, itemDay: string) => void;
  onClose: () => void;
}

/** One time of an event beside the calendar: its details, or the form to change it. */
function EventPanel(props: EventPanelProps) {
  const { base, isEditing, projects, zone, canSave, calendar, onEdit, onOpen, onClose } = props;
  const [isDeleting, setIsDeleting] = useState(false);
  const { data: shift } = useGetShiftQuery(
    { id: base?.item.event_id ?? '', day: base?.item.day ?? '', zone },
    { skip: !base || isEditing },
  );

  async function remove({ event, item }: EventBase) {
    const change = { event, day: item.day, action: 'delete', changes: {} } as const;
    const isDone = (await calendar.changeNow(change)) !== null;
    setIsDeleting(false);
    if (isDone) onClose();
  }

  const title = !base ? 'New event' : isEditing ? 'Edit event' : base.item.title;
  return (
    // The key moves the focus into the form once it is there.
    <Dialog key={title} title={title} size="side" isModal={props.isModal} onClose={onClose}>
      {isEditing || !base ? (
        <EventForm
          base={base}
          day={props.day}
          projects={projects}
          canSave={canSave}
          onSave={(from, changes, saveId, onRetry) =>
            from
              ? calendar.change({
                  event: from.event,
                  day: from.item.day,
                  action: 'change',
                  changes,
                  onRetry,
                })
              : calendar.create(saveId, changes, onRetry)
          }
          onPreview={(from, changes) =>
            from
              ? calendar.preview(
                  { event: from.event, day: from.item.day, action: 'change', changes },
                  from.event.repeat ? 'this' : 'all',
                )
              : calendar.previewNew(changes)
          }
          onRead={calendar.read}
          onSaved={({ event, new_event: added, scope }, { start }) => {
            const saved = added ?? event;
            if (!saved) return onClose();
            const local =
              start && (typeof start === 'string' ? start : dayOf(Date.parse(start.at), zone));
            // An exception keeps the name of its usual day. In a series, the moved day is the name.
            const own =
              start &&
              (typeof start === 'string' ? start : dayOf(Date.parse(start.at), start.zone));
            const itemDay = scope === 'this' && base ? base.item.day : (own ?? base?.item.day);
            onOpen(saved.id, local ?? null, itemDay ?? props.day);
          }}
          onClose={() => (base ? onEdit(false) : onClose())}
        />
      ) : (
        <EventDetails
          {...base}
          project={projects.find(({ id }) => id === base.event.project_id)?.title}
          clashes={props.clashes}
          shift={shift ?? null}
          zone={zone}
          canSave={canSave}
          onEdit={() => onEdit(true)}
          onDelete={() => (base.event.repeat ? void remove(base) : setIsDeleting(true))}
          onUndo={(exceptionDay) =>
            void calendar.changeNow({
              event: base.event,
              day: exceptionDay,
              action: 'undo',
              changes: {},
            })
          }
        />
      )}
      {base && isDeleting && (
        <DeleteDialog
          title={base.event.title}
          onCancel={() => setIsDeleting(false)}
          onDelete={() => remove(base)}
        />
      )}
    </Dialog>
  );
}

const dayOf = (at: number, zone: string) => wallClock(at, zone).slice(0, 10);

/** Sunday to Saturday. 4 January 2026 is a Sunday. */
const WEEKDAYS = Array.from({ length: 7 }, (_, index) => ({
  value: String(index),
  label: showDay(addDays('2026-01-04', index), { weekday: 'long' }),
}));

function loadWeekStart(): number {
  const saved = localStorage.getItem(WEEK_START);
  return saved && /^[0-6]$/.test(saved) ? Number(saved) : regionalWeekStart();
}

function titleOf(view: CalendarView, day: string, first: string, last: string): string {
  if (view === 'month') return showDay(day, { month: 'long', year: 'numeric' });
  const style = { day: 'numeric', month: 'long', year: 'numeric' } as const;
  if (view === 'day') return showDay(day, { ...style, weekday: 'long' });
  const format = new Intl.DateTimeFormat(undefined, { ...style, timeZone: 'UTC' });
  return `Week of ${format.formatRange(Date.parse(first), Date.parse(last))}`;
}

interface Address {
  view: CalendarView;
  day: string;
  /** The open event, and the day that names one time of it. */
  event: string;
  at: string;
  /** Not empty while the event is being changed. */
  edit: string;
}

/** Keeps the view in the address, so that a reload, a bookmark and the back button all work. */
function useAddress(usualView: CalendarView): [Address, (changes: Partial<Address>) => void] {
  const [params, setParams] = useSearchParams();
  const text = (name: string) => params.get(name) ?? '';
  const view = VIEWS.find((name) => name === text('view')) ?? usualView;
  const day = isRealDay(text('day')) ? text('day') : today();
  const setAddress = (changes: Partial<Address>) => {
    if (changes.day && !isRealDay(changes.day)) return; // The end of the calendar
    const next = new URLSearchParams(params);
    // The open event belongs to the page that was left.
    if (changes.day || changes.view) for (const name of ['event', 'at', 'edit']) next.delete(name);
    for (const [name, value] of Object.entries(changes)) {
      if (value === '') next.delete(name);
      else next.set(name, value);
    }
    // Opening something is a step that the back button undoes. Walking over the days is not.
    setParams(next, { replace: !changes.view && !changes.event && !changes.edit });
  };
  return [{ view, day, event: text('event'), at: text('at'), edit: text('edit') }, setAddress];
}

function isRealDay(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text) || text < FIRST_DAY || text > LAST_DAY) return false;
  // JavaScript reads 30 February as 2 March.
  return new Date(Date.parse(text) || 0).toISOString().startsWith(text);
}
