import type {
  Alerts,
  Erased,
  LogCheck,
  LogFilter,
  LogLine,
  Operation,
  OperationStatus,
  Preview,
  Revealed,
  Rule,
  Rules,
  Safety,
  Sample,
  SentPage,
  Verdict,
} from '@/types/safety';
import type { Failure } from '@/types/failure';
import { lumiApi, withSession } from './lumiApi';
import { download } from './request';

const V1 = '/api/v1';
/** Collecting or erasing everything reads and writes every file of Lumi. */
const EVERYTHING_TIMEOUT_MS = 900_000;
const VERIFY_TIMEOUT_MS = 120_000;
export const LOG_PAGE = 100;

/** An approval can change anything that Lumi keeps. */
const refreshAll = (_: unknown, error: unknown) =>
  error
    ? (['Approvals', 'Safety'] as const)
    : (['Approvals', 'Safety', 'Records', 'Record', 'Runs', 'Memories', 'Work'] as const);

const items = (answer: { items: Operation[] }) => answer.items;

/** The calls for approvals, rules, the log, privacy, and leaving with or without the data. */
export const safetyApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    getSafety: build.query<Safety, void>({
      query: () => ({ path: `${V1}/safety` }),
      providesTags: ['Safety', 'Settings'],
    }),
    getApprovals: build.query<Operation[], { status?: OperationStatus[]; id?: string[] }>({
      query: ({ status = [], id = [] }) => {
        const values = [...status.map((one) => ['status', one]), ...id.map((one) => ['id', one])];
        return { path: `${V1}/approvals?${new URLSearchParams(values)}` };
      },
      transformResponse: items,
      providesTags: ['Approvals'],
    }),
    decideApprovals: build.mutation<Operation[], { ids: string[]; decision: 'approve' | 'deny' }>({
      query: (body) => ({ path: `${V1}/approvals`, method: 'POST', body, timeoutMs: 60_000 }),
      transformResponse: items,
      invalidatesTags: refreshAll,
    }),
    getPreview: build.query<Preview, string>({
      query: (id) => ({ path: `${V1}/approvals/${id}/preview` }),
      keepUnusedDataFor: 0,
    }),
    undoAction: build.mutation<Operation[], string>({
      query: (id) => ({ path: `${V1}/approvals/${id}/undo`, method: 'POST' }),
      transformResponse: items,
      invalidatesTags: refreshAll,
    }),
    getRules: build.query<Rules, void>({
      query: () => ({ path: `${V1}/rules` }),
      providesTags: ['Rules', 'Files'],
    }),
    saveRules: build.mutation<Rules, Rule[]>({
      query: (rules) => ({ path: `${V1}/rules`, method: 'PUT', body: { rules } }),
      invalidatesTags: (_, error) => (error ? [] : ['Rules', 'Settings']),
    }),
    /** Says what is wrong with a place. Empty if nothing is. */
    checkPlace: build.query<string, string>({
      query: (where) => ({ path: `${V1}/rules/check`, method: 'POST', body: { where } }),
      transformResponse: (answer: { problem: string }) => answer.problem,
    }),
    testRules: build.mutation<Verdict, Sample>({
      query: (body) => ({ path: `${V1}/rules/test`, method: 'POST', body }),
    }),
    /** The newest lines first. Each further page begins before the last line of the one above. */
    getLog: build.infiniteQuery<{ items: LogLine[]; total: number }, LogFilter, number | null>({
      infiniteQueryOptions: {
        initialPageParam: null,
        getNextPageParam: ({ items }) =>
          items.length < LOG_PAGE ? undefined : items[items.length - 1]?.number,
      },
      query: ({ queryArg, pageParam }) => {
        const values = new URLSearchParams({ limit: String(LOG_PAGE) });
        for (const [name, value] of Object.entries(queryArg)) if (value) values.set(name, value);
        if (pageParam) values.set('before', String(pageParam));
        return { path: `${V1}/audit?${values}` };
      },
      keepUnusedDataFor: 0, // It grows all the time.
    }),
    getLogLine: build.query<LogLine | null, number>({
      query: (number) => ({ path: `${V1}/audit?limit=1&before=${number + 1}` }),
      transformResponse: (answer: { items: LogLine[] }) => answer.items[0] ?? null,
    }),
    verifyLog: build.mutation<LogCheck, void>({
      query: () => ({
        path: `${V1}/audit/verify`,
        method: 'POST',
        timeoutMs: VERIFY_TIMEOUT_MS,
      }),
    }),
    getSent: build.query<SentPage, { offset: number; limit: number }>({
      query: ({ offset, limit }) => ({
        path: `${V1}/privacy/sent?offset=${offset}&limit=${limit}`,
      }),
      providesTags: ['Usage', 'Rules', 'Settings'],
    }),
    /** A change and not a query, so that the details are not kept. */
    reveal: build.mutation<Revealed, { id: string; confirm: boolean }>({
      query: ({ id, confirm }) => ({
        path: `${V1}/privacy/sent/${id}/reveal?confirm=${confirm}`,
        method: 'POST',
      }),
    }),
    getAlerts: build.query<Alerts, void>({
      query: () => ({ path: `${V1}/alerts` }),
      providesTags: ['Safety'],
    }),
    seeAlert: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/alerts/${encodeURIComponent(id)}/seen`, method: 'POST' }),
      invalidatesTags: ['Safety'],
    }),
    countAll: build.query<{ counts: Record<string, number>; word: string }, void>({
      query: () => ({ path: `${V1}/erase` }),
      keepUnusedDataFor: 0,
    }),
    eraseAll: build.mutation<Erased, string>({
      query: (word) => ({
        path: `${V1}/erase`,
        method: 'POST',
        body: { word },
        timeoutMs: EVERYTHING_TIMEOUT_MS,
      }),
    }),
    /** Removes one item, or everything in the trash. */
    removeForGood: build.mutation<void, string | null>({
      query: (id) => ({
        path: id ? `${V1}/trash/${id}` : `${V1}/trash`,
        method: 'DELETE',
        timeoutMs: 120_000,
      }),
      invalidatesTags: refreshAll,
    }),
  }),
});

export const {
  useGetSafetyQuery,
  useGetApprovalsQuery,
  useDecideApprovalsMutation,
  useGetPreviewQuery,
  useUndoActionMutation,
  useGetRulesQuery,
  useSaveRulesMutation,
  useCheckPlaceQuery,
  useTestRulesMutation,
  useGetLogInfiniteQuery,
  useLazyGetLogLineQuery,
  useVerifyLogMutation,
  useGetSentQuery,
  useRevealMutation,
  useGetAlertsQuery,
  useSeeAlertMutation,
  useCountAllQuery,
  useEraseAllMutation,
  useRemoveForGoodMutation,
} = safetyApi;

/** Fetches a file and hands it to the browser to save. Returns what went wrong, or null. */
export async function saveFile(path: `/${string}`, name: string): Promise<Failure | null> {
  const result = await withSession((session) =>
    download(session, `${V1}${path}`, EVERYTHING_TIMEOUT_MS),
  );
  if ('failure' in result) return result.failure;
  const link = document.createElement('a');
  link.href = URL.createObjectURL(result.data);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
  return null;
}
