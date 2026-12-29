import type {
  Comparison,
  Meetings,
  MemoryList,
  OpenRun,
  Run,
  RunChanges,
  RunKind,
  Template,
  Why,
} from '@/types/runs';
import { lumiApi } from './lumiApi';

const V1 = '/api/v1';
/** Tidying up can ask a language model. */
const CLEAN_TIMEOUT_MS = 120_000;

const refreshRuns = (_: unknown, error: unknown) =>
  error ? [] : (['Runs', 'Records', 'Work'] as const);
const refreshMemories = (_: unknown, error: unknown) => (error ? [] : (['Memories'] as const));

type Started = { run: Run; is_known: boolean };
export type StartRun =
  | { kind: 'meeting'; save_id: string; title: string; text: string; day: string }
  | {
      kind: 'slides';
      save_id: string;
      topic: string;
      text: string;
      use_documents: boolean;
      count: number;
      template: Template;
      wish: string;
    }
  | { kind: 'email'; save_id: string; text: string; wish: string; use_documents: boolean };

const PLACES = { meeting: 'meetings', slides: 'slides', email: 'emails' };

/** The calls for the assistants that work in steps, their runs, and what Lumi remembers. */
export const runsApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    startRun: build.mutation<Started, StartRun>({
      query: ({ kind, ...body }) => ({ path: `${V1}/${PLACES[kind]}`, method: 'POST', body }),
      invalidatesTags: refreshRuns,
    }),
    getRuns: build.query<
      { runs: Run[]; total: number },
      { kind?: RunKind; only_main?: boolean; offset?: number; limit?: number }
    >({
      query: (query) => {
        const values = Object.entries(query).map(([name, value]) => [name, String(value)]);
        return { path: `${V1}/runs?${new URLSearchParams(values)}` };
      },
      providesTags: ['Runs'],
    }),
    getRun: build.query<OpenRun, string>({
      query: (id) => ({ path: `${V1}/runs/${encodeURIComponent(id)}` }),
      providesTags: ['Runs'],
    }),
    compareRuns: build.query<Comparison, { one: string; two: string }>({
      query: (runs) => ({ path: `${V1}/runs/compare?${new URLSearchParams(runs)}` }),
      providesTags: ['Runs'],
    }),
    changeRun: build.mutation<Run, { id: string; what: 'resume' | 'stop' | 'keep' }>({
      query: ({ id, what }) => ({ path: `${V1}/runs/${id}/${what}`, method: 'POST' }),
      invalidatesTags: refreshRuns,
    }),
    /** Without a step, everything is done again. */
    runAgain: build.mutation<
      Run,
      { id: string; saveId: string; fromStep: string; changes: RunChanges }
    >({
      query: ({ id, saveId, fromStep, changes }) => ({
        path: `${V1}/runs/${id}/again`,
        method: 'POST',
        body: { save_id: saveId, from_step: fromStep, changes },
      }),
      invalidatesTags: refreshRuns,
    }),
    removeRun: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/runs/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshRuns,
    }),
    saveEmailDraft: build.mutation<void, { id: string; subject: string; text: string }>({
      query: ({ id, ...body }) => ({ path: `${V1}/runs/${id}/draft`, method: 'PUT', body }),
      invalidatesTags: refreshRuns,
    }),
    getMeetings: build.query<Meetings, void>({
      query: () => ({ path: `${V1}/meetings` }),
      providesTags: ['Runs', 'Records'],
    }),
    getMemories: build.query<MemoryList, string>({
      query: (words) => ({ path: `${V1}/memories?${new URLSearchParams({ q: words })}` }),
      providesTags: ['Memories', 'Settings'],
    }),
    getWhy: build.query<Why, string>({
      query: (id) => ({ path: `${V1}/memories/${encodeURIComponent(id)}` }),
      providesTags: ['Memories'],
    }),
    addMemory: build.mutation<string, { saveId: string; text: string }>({
      query: ({ saveId, text }) => ({
        path: `${V1}/memories`,
        method: 'POST',
        body: { save_id: saveId, text },
      }),
      invalidatesTags: refreshMemories,
    }),
    changeMemory: build.mutation<
      void,
      { id: string; saveId: string; version: number; text: string }
    >({
      query: ({ id, saveId, version, text }) => ({
        path: `${V1}/memories/${id}`,
        method: 'PATCH',
        body: { save_id: saveId, base_version: version, text },
      }),
      invalidatesTags: refreshMemories,
    }),
    decideMemory: build.mutation<void, { id: string; keep: 'this' | 'both' | 'back' }>({
      query: ({ id, keep }) => ({
        path: `${V1}/memories/${id}/decide`,
        method: 'POST',
        body: { keep },
      }),
      invalidatesTags: refreshMemories,
    }),
    forgetMemory: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/memories/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshMemories,
    }),
    cleanMemories: build.mutation<{ merged: number; dropped: number; conflicts: number }, void>({
      query: () => ({
        path: `${V1}/memories/clean`,
        method: 'POST',
        timeoutMs: CLEAN_TIMEOUT_MS,
      }),
      invalidatesTags: refreshMemories,
    }),
  }),
});

export const {
  useStartRunMutation,
  useGetRunsQuery,
  useGetRunQuery,
  useCompareRunsQuery,
  useChangeRunMutation,
  useRunAgainMutation,
  useRemoveRunMutation,
  useSaveEmailDraftMutation,
  useGetMeetingsQuery,
  useGetMemoriesQuery,
  useGetWhyQuery,
  useAddMemoryMutation,
  useChangeMemoryMutation,
  useDecideMemoryMutation,
  useForgetMemoryMutation,
  useCleanMemoriesMutation,
} = runsApi;
