import type {
  CostReport,
  Expected,
  FoundRun,
  HealthReport,
  OwnCase,
  RecentRun,
  TestKind,
  TestList,
  TestOrder,
  WholeTest,
} from '@/types/monitoring';
import { lumiApi } from './lumiApi';

const V1 = '/api/v1';
const TESTS = `${V1}/quality-tests`;
/** A model writes the questions, which can take a while. */
const WRITE_TIMEOUT_MS = 120_000;
const refreshTests = (_: unknown, error: unknown) => (error ? [] : (['Tests', 'Work'] as const));

/** The calls for monitoring and for the quality tests, with their results cached. */
export const monitoringApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    getCosts: build.query<CostReport, string>({
      query: (zone) => ({ path: `${V1}/costs?${new URLSearchParams({ zone })}` }),
      providesTags: ['Usage', 'Settings'],
    }),
    getActivity: build.query<
      { items: RecentRun[]; total: number },
      { offset: number; limit: number }
    >({
      query: ({ offset, limit }) => ({ path: `${V1}/activity?offset=${offset}&limit=${limit}` }),
      providesTags: ['Usage'],
    }),
    findRun: build.query<FoundRun, string>({
      query: (id) => ({ path: `${V1}/activity/${encodeURIComponent(id)}` }),
    }),
    getHealthReport: build.query<HealthReport, void>({
      query: () => ({ path: `${V1}/health-report` }),
      providesTags: ['Settings', 'Tests'],
    }),
    clearCrashes: build.mutation<void, void>({
      query: () => ({ path: `${V1}/crash-reports`, method: 'DELETE' }),
      invalidatesTags: refreshTests,
    }),
    getTests: build.query<TestList, { offset: number; limit: number }>({
      query: ({ offset, limit }) => ({ path: `${TESTS}?offset=${offset}&limit=${limit}` }),
      providesTags: ['Tests'],
    }),
    getTest: build.query<WholeTest, string>({
      query: (id) => ({ path: `${TESTS}/${id}` }),
      providesTags: ['Tests'],
    }),
    getExpected: build.query<Expected, { kind: TestKind; assistant: string; repeats: number }>({
      query: ({ kind, assistant, repeats }) => ({
        path: `${TESTS}/expected?${new URLSearchParams({ kind, assistant, repeats: String(repeats) })}`,
      }),
      providesTags: ['Tests', 'Models'],
    }),
    startTest: build.mutation<WholeTest, TestOrder>({
      query: (body) => ({ path: TESTS, method: 'POST', body }),
      invalidatesTags: refreshTests,
    }),
    stopTest: build.mutation<WholeTest, string>({
      query: (id) => ({ path: `${TESTS}/${id}/stop`, method: 'POST' }),
      invalidatesTags: refreshTests,
    }),
    removeTest: build.mutation<void, string>({
      query: (id) => ({ path: `${TESTS}/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshTests,
    }),
    getCases: build.query<OwnCase[], string>({
      query: (assistant) => ({ path: `${TESTS}/cases?${new URLSearchParams({ assistant })}` }),
      transformResponse: (answer: { cases: OwnCase[] }) => answer.cases,
      providesTags: ['Tests'],
    }),
    writeCases: build.mutation<void, { assistant: string; count: number }>({
      query: (body) => ({
        path: `${TESTS}/cases`,
        method: 'POST',
        body,
        timeoutMs: WRITE_TIMEOUT_MS,
      }),
      invalidatesTags: refreshTests,
    }),
    changeCase: build.mutation<OwnCase, OwnCase>({
      query: ({ id, ...body }) => ({ path: `${TESTS}/cases/${id}`, method: 'PUT', body }),
      invalidatesTags: refreshTests,
    }),
    removeCase: build.mutation<void, string>({
      query: (id) => ({ path: `${TESTS}/cases/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshTests,
    }),
  }),
});

export const {
  useGetCostsQuery,
  useGetActivityQuery,
  useFindRunQuery,
  useGetHealthReportQuery,
  useClearCrashesMutation,
  useGetTestsQuery,
  useGetTestQuery,
  useGetExpectedQuery,
  useStartTestMutation,
  useStopTestMutation,
  useRemoveTestMutation,
  useGetCasesQuery,
  useWriteCasesMutation,
  useChangeCaseMutation,
  useRemoveCaseMutation,
} = monitoringApi;
