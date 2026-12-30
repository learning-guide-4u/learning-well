import { useEffect, useState } from 'react';
import { readReply, workApi } from '@/api/workApi';
import { useAppDispatch } from '@/store/store';
import type { Action, Message, ReplyEnd, Route } from '@/types/work';

/** Text can arrive in hundreds of small pieces. The screen changes at most this often. */
const SHOW_EVERY_MS = 50;
const RECONNECT_WAITS_MS = [500, 2_000];

const NOTHING_NEW = { actions: [], routes: [], note: '', problem: '' };

export interface ReplyView {
  text: string;
  /** Null while it is being written. */
  end: ReplyEnd | null;
  connection: 'ok' | 'reconnecting' | 'lost' | 'resumed';
  actions: Action[];
  /** Who writes it, if Lumi has chosen. */
  routes: Route[];
  /** What happens behind the scenes, such as that another model is asked. */
  note: string;
  /** Why it could not be written or finished. */
  problem: string;
}

/**
 * Reads a reply while it is written. If the connection breaks off, it comes back by itself and goes
 * on after the last word it has. Only after some tries the user has to decide.
 */
export function useReply(message: Message, isWriting: boolean) {
  const dispatch = useAppDispatch();
  const [view, setView] = useState<ReplyView | null>(null);
  const [reading, setReading] = useState(0);
  const { id } = message;

  useEffect(() => {
    if (!isWriting) return;
    const stop = new AbortController();
    const { signal } = stop;
    let text = '';
    let at = 0;
    let round = 0;
    let news: Pick<ReplyView, 'actions' | 'routes' | 'note' | 'problem'> = NOTHING_NEW;
    let end: ReplyEnd | null = null;
    let connection: ReplyView['connection'] = 'ok';
    let timer: ReturnType<typeof setTimeout> | undefined;

    function show() {
      clearTimeout(timer);
      timer = undefined;
      setView({ text, end, connection, ...news });
    }

    async function follow() {
      for (let failures = 0; ; failures += 1) {
        await readReply(id, { start: at, round }, signal, (line) => {
          if (connection === 'reconnecting') connection = 'resumed';
          failures = 0;
          // Another model began anew, because the first one failed in the middle.
          text = line.round === round ? text + line.text : line.text;
          round = line.round;
          if (line.actions.length > news.actions.length) {
            dispatch(workApi.util.invalidateTags(['Records', 'Record']));
          }
          news = {
            actions: line.actions,
            routes: line.routes,
            note: line.note,
            problem: line.problem,
          };
          at = line.at;
          end = line.end;
          timer ??= setTimeout(show, SHOW_EVERY_MS);
        });
        if (signal.aborted) return;
        const wait = RECONNECT_WAITS_MS[failures];
        connection = end ? connection : wait === undefined ? 'lost' : 'reconnecting';
        // Before the first piece there is nothing new to show, so the saved text stays.
        if (at || end) show();
        else setView((last) => ({ text: '', end, ...NOTHING_NEW, ...last, connection }));
        if (end || wait === undefined) break;
        await new Promise((resolve) => setTimeout(resolve, wait));
        if (signal.aborted) return;
      }
      if (end) dispatch(workApi.util.invalidateTags(['Messages', 'Usage']));
    }

    void follow();
    return () => {
      stop.abort();
      clearTimeout(timer);
    };
  }, [id, isWriting, reading, dispatch]);

  // Once nobody writes any more, what was saved is right, unless this window has read to the end.
  const isLive = isWriting || view !== null;
  const known = isWriting || view?.end ? view : null;
  const shown: ReplyView = known ?? {
    text: message.text,
    end: isWriting ? null : message.state,
    connection: 'ok',
    actions: message.actions,
    routes: message.routes,
    note: '',
    problem: message.problem,
  };
  return { ...shown, isLive, readAgain: () => setReading((number) => number + 1) };
}
