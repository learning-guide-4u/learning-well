import type {
  CallText,
  Choice,
  ChoiceOutcome,
  ComparedAnswer,
  ModelCall,
  ModelList,
  ModelValues,
  Spent,
  Usage,
} from '@/types/models';
import { lumiApi, withSession } from './lumiApi';
import { readLines } from './request';

const V1 = '/api/v1';
/** A new model is tried before anything depends on it, which can take a while. */
const CHECK_TIMEOUT_MS = 40_000;
/** Two long answers can take minutes. */
const COMPARE_QUIET_MS = 600_000;

const refreshModels = (_: unknown, error: unknown) =>
  error ? [] : (['Models', 'Settings', 'Usage', 'Status'] as const);

/** The calls for the language models and for what they cost, with their results cached. */
export const modelsApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    getModels: build.query<ModelList, void>({
      query: () => ({ path: `${V1}/models` }),
      providesTags: ['Models'],
    }),
    /** Reads the keys again, and asks each provider which models it has. */
    refreshModels: build.mutation<ModelList, void>({
      query: () => ({
        path: `${V1}/models/refresh`,
        method: 'POST',
        timeoutMs: CHECK_TIMEOUT_MS,
      }),
      invalidatesTags: refreshModels,
    }),
    saveModel: build.mutation<ModelList, ModelValues>({
      query: (body) => ({
        path: `${V1}/models`,
        method: 'PUT',
        body,
        timeoutMs: CHECK_TIMEOUT_MS,
      }),
      invalidatesTags: refreshModels,
    }),
    forgetModel: build.mutation<ModelList, string>({
      query: (id) => ({ path: `${V1}/models/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshModels,
    }),
    chooseModels: build.mutation<ChoiceOutcome, Choice>({
      query: (body) => ({
        path: `${V1}/models/choice`,
        method: 'POST',
        body,
        timeoutMs: CHECK_TIMEOUT_MS,
      }),
      invalidatesTags: refreshModels,
    }),
    getUsage: build.query<Usage, string>({
      query: (zone) => ({ path: `${V1}/usage?${new URLSearchParams({ zone })}` }),
      providesTags: ['Usage'],
    }),
    getSpent: build.query<{ items: Spent[]; total: number }, { offset: number; limit: number }>({
      query: ({ offset, limit }) => ({
        path: `${V1}/usage/answers?offset=${offset}&limit=${limit}`,
      }),
      providesTags: ['Usage'],
    }),
    getReplyCalls: build.query<ModelCall[], string>({
      query: (replyId) => ({ path: `${V1}/usage/replies/${replyId}` }),
      providesTags: ['Usage'],
    }),
    /** Never kept, because it holds everything that was said. */
    getCallText: build.query<CallText, string>({
      query: (callId) => ({ path: `${V1}/usage/calls/${callId}/text` }),
      keepUnusedDataFor: 0,
    }),
  }),
});

export const {
  useGetModelsQuery,
  useRefreshModelsMutation,
  useSaveModelMutation,
  useForgetModelMutation,
  useChooseModelsMutation,
  useGetUsageQuery,
  useGetSpentQuery,
  useGetReplyCallsQuery,
  useGetCallTextQuery,
} = modelsApi;

/** Asks two models the same. Each answer arrives when it is ready. */
export const compareModels = (
  body: { question: string; models: string[] },
  signal: AbortSignal,
  onAnswer: (answer: ComparedAnswer) => void,
) =>
  withSession((session) =>
    readLines(session, `${V1}/models/compare`, {
      method: 'POST',
      body,
      signal,
      quietMs: COMPARE_QUIET_MS,
      onLine: (line) => onAnswer(line as ComparedAnswer),
    }),
  );
