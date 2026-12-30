import { useEffect } from 'react';
import { followNews, useGetJobsQuery, workApi } from '@/api/workApi';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppDispatch, useAppSelector } from '@/store/store';
import type { Job, News } from '@/types/work';
import { localZone } from '@/utils/dates';
import { whenOf } from '@/utils/work';

/** News is collected this long, so that a fast import cannot redraw the page all the time. */
const COLLECT_MS = 300;
const WAITS_MS = [1_000, 3_000, 10_000];
const NO_JOBS: Job[] = [];
/** Asks only for the numbers and the reminders that rang. */
const NUMBERS = { limit: 0 };

/**
 * Keeps one connection open that brings the news about all jobs and uploads, and puts the news
 * into the cached lists. Returns how many jobs are active, and the reminders that rang.
 */
export function useLiveFeed() {
  const dispatch = useAppDispatch();
  const isReachable = useAppSelector(selectConnectionStatus) === 'connected';
  // The feed can fail while the rest works, so the numbers are also asked for now and then.
  const { data } = useGetJobsQuery(NUMBERS, {
    pollingInterval: 15_000,
    skipPollingIfUnfocused: true,
    refetchOnFocus: true,
  });

  useEffect(() => {
    if (!isReachable) return;
    const end = new AbortController();
    const waiting = new Map<string, Job>();
    let mustReload = false;
    let hasNewSteps = false;
    let mustAsk = false;
    let hasTestNews = false;
    let hasFlowNews = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    function apply() {
      timer = undefined;
      const jobs = [...waiting.values()];
      waiting.clear();
      if (mustReload) dispatch(workApi.util.invalidateTags(['Work']));
      else for (const job of jobs) dispatch(showProgress(job));
      // A meeting adds tasks, and each step costs something.
      if (hasNewSteps) dispatch(workApi.util.invalidateTags(['Runs', 'Records', 'Usage']));
      if (hasFlowNews) dispatch(workApi.util.invalidateTags(['FlowRuns', 'Records', 'Usage']));
      if (hasTestNews) dispatch(workApi.util.invalidateTags(['Tests', 'Usage']));
      if (mustAsk) dispatch(workApi.util.invalidateTags(['Safety', 'Approvals']));
      mustReload = false;
      hasNewSteps = false;
      hasFlowNews = false;
      mustAsk = false;
      hasTestNews = false;
    }

    function hear(news: News) {
      if (news.about === 'job') {
        const job = news.item;
        waiting.set(job.id, job);
        // While a job runs, only its numbers change. For anything else, the lists change too.
        if (job.status !== 'running' || job.done === 0) mustReload = true;
        if (job.kind === 'import' && ['done', 'cancelled'].includes(job.status)) {
          dispatch(workApi.util.invalidateTags(['Records']));
        }
        if (job.kind === 'index' && job.status !== 'running') {
          dispatch(workApi.util.invalidateTags(['Documents']));
        }
        if (job.kind === 'test') hasTestNews = true;
        if (job.kind === 'reminder' && job.status === 'done') notify(job);
      } else if (news.about === 'run') hasNewSteps = true;
      else if (news.about === 'workflow') hasFlowNews = true;
      else if (news.about === 'test') hasTestNews = true;
      else if (news.about === 'safety') mustAsk = true;
      else if (news.about === 'start' || news.item?.status !== 'uploading') mustReload = true;
      if (news.about === 'start') mustAsk = true;
      timer ??= setTimeout(apply, COLLECT_MS);
    }

    async function follow() {
      for (let attempt = 0; !end.signal.aborted; attempt += 1) {
        await oneHiddenWindow(end.signal, async (signal) => {
          await followNews(localZone(), signal, (news) => {
            attempt = 0;
            hear(news);
          });
        });
        await pause(WAITS_MS[Math.min(attempt, WAITS_MS.length - 1)] ?? 0, end.signal);
      }
    }

    void follow();
    return () => {
      end.abort();
      clearTimeout(timer);
    };
  }, [dispatch, isReachable]);

  const { waiting = 0, running = 0, retrying = 0 } = data?.counts ?? {};
  return { active: waiting + running + retrying, unseen: data?.unseen ?? NO_JOBS };
}

/** Puts the progress of a job into every list that shows it, without a new request. */
function showProgress(job: Job) {
  type State = Parameters<typeof workApi.util.selectInvalidatedBy>[0];
  return (dispatch: ReturnType<typeof useAppDispatch>, getState: () => State) => {
    for (const list of workApi.util.selectInvalidatedBy(getState(), ['Work'])) {
      if (list.endpointName === 'getJobs') {
        dispatch(
          workApi.util.updateQueryData('getJobs', list.originalArgs as object, (page) => {
            const index = page.jobs.findIndex(({ id }) => id === job.id);
            if (index >= 0) page.jobs[index] = job;
          }),
        );
      } else if (list.endpointName === 'getUploads') {
        dispatch(
          workApi.util.updateQueryData('getUploads', undefined, (uploads) => {
            for (const upload of uploads) if (upload.job?.id === job.id) upload.job = job;
          }),
        );
      }
    }
  };
}

/**
 * A browser allows six connections to one address. So of all hidden windows only one keeps its
 * feed, and it can still ring. The others wait until the user comes back to them.
 */
async function oneHiddenWindow(end: AbortSignal, work: (signal: AbortSignal) => Promise<void>) {
  const change = new AbortController();
  const onChange = () => change.abort();
  document.addEventListener('visibilitychange', onChange);
  const signal = AbortSignal.any([end, change.signal]);
  try {
    if (document.visibilityState === 'hidden' && navigator.locks) {
      await navigator.locks.request('lumi.hidden-feed', { signal }, () => work(signal));
    } else await work(signal);
  } catch {
    // The user came back while this window was waiting for its turn.
  } finally {
    document.removeEventListener('visibilitychange', onChange);
  }
}

/** Shows a message of the computer itself, if the user allowed it and does not see Lumi now. */
function notify(job: Job) {
  if (document.visibilityState !== 'hidden') return;
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  const message = new Notification(job.title, { body: whenOf(job.due_at), tag: job.id });
  message.onclick = () => window.focus();
}

function pause(milliseconds: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, milliseconds);
    signal.addEventListener('abort', () => {
      clearTimeout(timer);
      resolve();
    });
  });
}
