import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import type { CalendarEvent, CalendarItem, EventException, Shift } from '@/types/api';
import { isElsewhere, ownTime, placeOf, showMoment, showRepeat, showTimes } from '@/utils/calendar';
import { showDay, wallClock } from '@/utils/dates';
import { formatTime } from '@/utils/formatTime';
import styles from './EventDetails.module.scss';

interface EventDetailsProps {
  item: CalendarItem;
  event: CalendarEvent;
  project: string | undefined;
  /** The events that overlap this one. */
  clashes: CalendarItem[];
  shift: Shift | null;
  zone: string;
  /** False while the backend cannot be reached. */
  canSave: boolean;
  onEdit: () => void;
  onDelete: () => void;
  /** Brings one time of the series back to normal. */
  onUndo: (day: string) => void;
}

/** Everything about one time of an event, on the user's clock and on its own. */
export function EventDetails(props: EventDetailsProps) {
  const { item, event, project, clashes, shift, zone, canSave } = props;
  const { start, end } = item;
  const own = event.exceptions.find(({ day }) => day === item.day);
  const hasOwnStart = typeof start !== 'string' && isElsewhere(start, zone);
  const hasOwnEnd = typeof end !== 'string' && isElsewhere(end, zone);
  const isOneZone = hasOwnStart && hasOwnEnd && start.zone === end.zone;
  return (
    <div className={styles.details}>
      <div className={styles.actions}>
        <Button variant="secondary" icon="pencil" disabled={!canSave} onClick={props.onEdit}>
          Edit
        </Button>
        <Button variant="ghost" icon="trash-2" disabled={!canSave} onClick={props.onDelete}>
          Delete
        </Button>
      </div>
      <dl>
        <Row name={`Your time (${placeOf(zone)})`}>{showTimes(item, zone)}</Row>
        {isOneZone ? (
          <Row name={`Event time (${placeOf(start.zone)})`}>
            {`${ownTime(start, zone)} – ${ownTime(end, zone)}`}
          </Row>
        ) : (
          <>
            {hasOwnStart && (
              <Row name={`Starts in ${placeOf(start.zone)}`}>{ownTime(start, zone)}</Row>
            )}
            {hasOwnEnd && <Row name={`Ends in ${placeOf(end.zone)}`}>{ownTime(end, zone)}</Row>}
          </>
        )}
        {event.repeat && <Row name="Repeats">{showRepeat(event, event.repeat)}</Row>}
        {project && <Row name="Project">{project}</Row>}
        {item.location && <Row name="Place">{item.location}</Row>}
        {event.attendees.length > 0 && <Row name="People">{event.attendees.join(', ')}</Row>}
        {item.notes && <Row name="Notes">{item.notes}</Row>}
      </dl>
      {shift && <p className={styles.shift}>{describeShift(shift, zone)}</p>}
      {clashes.length > 0 && (
        <section className={styles.clashes}>
          <h3>
            <Icon name="triangle-alert" /> Clashes with
          </h3>
          <ul>
            {clashes.map((clash) => (
              <li key={`${clash.event_id} ${clash.day}`}>
                <strong>{clash.title}</strong>, {showTimes(clash, zone)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {own && item.exception && (
        <p>
          This time was {item.exception}. {own.reason}
        </p>
      )}
      {event.exceptions.length > 0 && (
        <section>
          <h3>Exceptions in this series</h3>
          <ul className={styles.exceptions}>
            {event.exceptions.map((exception) => {
              const day = showDay(exception.day, {
                weekday: 'short',
                day: 'numeric',
                month: 'short',
              });
              return (
                <li key={exception.day}>
                  <span>
                    <strong>{day}</strong> {describeException(exception, zone)}
                  </span>
                  <Button
                    variant="ghost"
                    aria-label={`Undo the exception on ${day}`}
                    disabled={!canSave}
                    onClick={() => props.onUndo(exception.day)}
                  >
                    Undo
                  </Button>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}

function Row({ name, children }: { name: string; children: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function describeException({ skipped, start, reason }: EventException, zone: string): string {
  const what = skipped ? 'Skipped' : start ? `Moved to ${showMoment(start, zone)}` : 'Changed';
  return reason ? `${what} (${reason})` : what;
}

function describeShift({ start, zones }: Shift, zone: string): string {
  const at = Date.parse(start);
  const day = showDay(wallClock(at, zone).slice(0, 10), { day: 'numeric', month: 'long' });
  const places = new Intl.ListFormat('en').format(zones.map(placeOf));
  return `From ${day}, this event is at ${formatTime(at, zone)} for you, because the clocks change in ${places}.`;
}
