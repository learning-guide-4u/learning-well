import type {
  Answer,
  Contradiction,
  Documents,
  OpenPassage,
  Quality,
  Question,
  TestQuestion,
} from '@/types/documents';
import { localZone } from '@/utils/dates';
import { lumiApi } from './lumiApi';

const DOCUMENTS = '/api/v1/documents';
/** The first question also loads the model for the search by meaning. */
const ANSWER_TIMEOUT_MS = 180_000;
const RUN_TIMEOUT_MS = 180_000;

const refreshDocuments = (_: unknown, error: unknown) =>
  error ? [] : (['Documents', 'Work'] as const);

/** The calls for the indexed folders, answers with sources, and how good the search is. */
export const documentsApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    getDocuments: build.query<Documents, void>({
      query: () => ({ path: DOCUMENTS }),
      providesTags: ['Documents'],
    }),
    indexFolder: build.mutation<{ job_id: string }, string>({
      query: (path) => ({ path: `${DOCUMENTS}/folders`, method: 'POST', body: { path } }),
      invalidatesTags: refreshDocuments,
    }),
    forgetFolder: build.mutation<void, string>({
      query: (id) => ({ path: `${DOCUMENTS}/folders/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshDocuments,
    }),
    readAgain: build.mutation<{ job_id: string }, { id: string; repair: boolean }>({
      query: ({ id, repair }) => ({
        path: `${DOCUMENTS}/folders/${id}/runs`,
        method: 'POST',
        body: { repair },
      }),
      invalidatesTags: refreshDocuments,
    }),
    /** The answer is kept together with its question, for when the user comes back to it. */
    ask: build.mutation<{ asked: Question; answer: Answer }, Question>({
      query: (question) => ({
        path: `${DOCUMENTS}/ask`,
        method: 'POST',
        body: { ...question, zone: localZone() },
        timeoutMs: ANSWER_TIMEOUT_MS,
      }),
      transformResponse: (answer: Answer, _, asked) => ({ asked, answer }),
      invalidatesTags: (_, error) => (error ? [] : ['Contradictions', 'Usage']),
    }),
    getPassage: build.query<OpenPassage, { key: string; marked: string }>({
      query: ({ key, marked }) => ({
        path: `${DOCUMENTS}/passages/${encodeURIComponent(key)}?${new URLSearchParams({ marked })}`,
      }),
      providesTags: ['Documents'],
    }),
    getContradictions: build.query<Contradiction[], void>({
      query: () => ({ path: `${DOCUMENTS}/contradictions` }),
      transformResponse: (response: { contradictions: Contradiction[] }) => response.contradictions,
      providesTags: ['Documents', 'Contradictions'],
    }),
    decide: build.mutation<void, Pick<Contradiction, 'id' | 'status' | 'choice'>>({
      query: ({ id, ...body }) => ({
        path: `${DOCUMENTS}/contradictions/${id}`,
        method: 'PATCH',
        body,
      }),
      invalidatesTags: (_, error) => (error ? [] : ['Contradictions']),
    }),
    getQuality: build.query<Quality, void>({
      query: () => ({ path: `${DOCUMENTS}/quality` }),
      providesTags: ['Quality'],
    }),
    runQuestions: build.mutation<Quality, void>({
      query: () => ({
        path: `${DOCUMENTS}/quality/runs`,
        method: 'POST',
        timeoutMs: RUN_TIMEOUT_MS,
      }),
      invalidatesTags: (_, error) => (error ? [] : ['Quality']),
    }),
    saveQuestion: build.mutation<void, Omit<TestQuestion, 'place'>>({
      query: (body) => ({ path: `${DOCUMENTS}/quality/questions`, method: 'PUT', body }),
      invalidatesTags: (_, error) => (error ? [] : ['Quality']),
    }),
    removeQuestion: build.mutation<void, string>({
      query: (id) => ({ path: `${DOCUMENTS}/quality/questions/${id}`, method: 'DELETE' }),
      invalidatesTags: (_, error) => (error ? [] : ['Quality']),
    }),
  }),
});

export const {
  useGetDocumentsQuery,
  useIndexFolderMutation,
  useForgetFolderMutation,
  useReadAgainMutation,
  useAskMutation,
  useGetPassageQuery,
  useGetContradictionsQuery,
  useDecideMutation,
  useGetQualityQuery,
  useRunQuestionsMutation,
  useSaveQuestionMutation,
  useRemoveQuestionMutation,
} = documentsApi;
