import type {
  Assistant,
  Chat,
  Job,
  JobPage,
  JobQuery,
  Message,
  MessagePage,
  News,
  PausableKind,
  ReminderItem,
  ReplyLine,
  Upload,
} from '@/types/work';
import { localZone } from '@/utils/dates';
import { lumiApi, withSession } from './lumiApi';
import { readLines, request } from './request';

/** Pieces are small enough that a bad connection repeats little, and that the bar moves. */
export const PIECE_BYTES = 2_000_000;
const PIECE_TIMEOUT_MS = 60_000;
/** The backend gives a sign of life more often than this. */
const FEED_QUIET_MS = 40_000;
const REPLY_QUIET_MS = 30_000;

const V1 = '/api/v1';
const refreshWork = (_: unknown, error: unknown) => (error ? [] : (['Work'] as const));

/** The calls for chats, jobs, reminders and uploads, with their results cached. */
export const workApi = lumiApi.injectEndpoints({
  endpoints: (build) => ({
    getJobs: build.query<JobPage, JobQuery>({
      query: ({ status = [], ...query }) => {
        const values = new URLSearchParams(status.map((name) => ['status', name]));
        for (const [name, value] of Object.entries(query)) values.set(name, String(value));
        return { path: `${V1}/jobs?${values}` };
      },
      providesTags: ['Work'],
    }),
    pauseJobs: build.mutation<void, PausableKind[]>({
      query: (kinds) => ({ path: `${V1}/jobs/paused`, method: 'PUT', body: { kinds } }),
      invalidatesTags: refreshWork,
    }),
    cancelJob: build.mutation<Job, string>({
      query: (id) => ({ path: `${V1}/jobs/${id}/cancel`, method: 'POST' }),
      invalidatesTags: refreshWork,
    }),
    retryJob: build.mutation<Job, string>({
      query: (id) => ({ path: `${V1}/jobs/${id}/retry`, method: 'POST' }),
      invalidatesTags: refreshWork,
    }),
    markSeen: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/jobs/${id}/seen`, method: 'POST' }),
      invalidatesTags: refreshWork,
    }),
    /** Reminders are saved as records, so a change of records loads them again too. */
    getReminders: build.query<ReminderItem[], void>({
      query: () => ({ path: `${V1}/reminders` }),
      transformResponse: (response: { items: ReminderItem[] }) => response.items,
      providesTags: ['Work', 'Records'],
    }),
    getUploads: build.query<Upload[], void>({
      query: () => ({ path: `${V1}/uploads` }),
      transformResponse: (response: { uploads: Upload[] }) => response.uploads,
      providesTags: ['Work'],
    }),
    removeUpload: build.mutation<void, string>({
      query: (id) => ({ path: `${V1}/uploads/${id}`, method: 'DELETE' }),
      invalidatesTags: refreshWork,
    }),
    getChats: build.query<{ chats: Chat[]; total: number }, number>({
      query: (limit) => ({ path: `${V1}/chats?limit=${limit}` }),
      providesTags: ['Records', 'Messages'],
    }),
    getMessages: build.query<MessagePage, { chatId: string; before?: string }>({
      query: ({ chatId, before }) => ({
        path: `${V1}/chats/${encodeURIComponent(chatId)}/messages${before ? `?before=${before}` : ''}`,
      }),
      providesTags: ['Messages'],
    }),
    /** While it is paused, Lumi learns nothing about the user from this chat. */
    pauseLearning: build.mutation<void, { chatId: string; isPaused: boolean }>({
      query: ({ chatId, isPaused }) => ({
        path: `${V1}/chats/${chatId}`,
        method: 'PATCH',
        body: { learning_paused: isPaused },
      }),
      invalidatesTags: (_, error) => (error ? [] : ['Messages']),
    }),
    sendMessage: build.mutation<
      { message: Message; reply: Message },
      { saveId: string; chatId: string | null; text: string; assistant: Assistant }
    >({
      query: ({ saveId, chatId, text, assistant }) => ({
        path: `${V1}/chats/messages`,
        method: 'POST',
        body: { save_id: saveId, chat_id: chatId, text, assistant, zone: localZone() },
      }),
      invalidatesTags: (_, error) => (error ? [] : ['Messages']),
    }),
    stopReply: build.mutation<Message, string>({
      query: (id) => ({ path: `${V1}/replies/${id}/stop`, method: 'POST' }),
      invalidatesTags: ['Messages'],
    }),
    continueReply: build.mutation<Message, { id: string; fromStart: boolean }>({
      query: ({ id, fromStart }) => ({
        path: `${V1}/replies/${id}/continue`,
        method: 'POST',
        body: { from_start: fromStart, zone: localZone() },
      }),
      invalidatesTags: ['Messages'],
    }),
  }),
});

export const {
  useGetJobsQuery,
  usePauseJobsMutation,
  useCancelJobMutation,
  useRetryJobMutation,
  useMarkSeenMutation,
  useGetRemindersQuery,
  useGetUploadsQuery,
  useRemoveUploadMutation,
  useGetChatsQuery,
  useGetMessagesQuery,
  usePauseLearningMutation,
  useSendMessageMutation,
  useStopReplyMutation,
  useContinueReplyMutation,
} = workApi;

// These are not cached calls: a file and a running text do not belong in the Redux store.

/**
 * Reads a reply while it is written, from a place in it. It ends without `end` if it breaks off. The
 * round goes up when the reply is written anew, and then the place does not count.
 */
export const readReply = (
  id: string,
  { start, round }: { start: number; round: number },
  signal: AbortSignal,
  onLine: (line: ReplyLine) => void,
) =>
  withSession((session) =>
    readLines(session, `${V1}/replies/${id}?start=${start}&round=${round}`, {
      signal,
      quietMs: REPLY_QUIET_MS,
      onLine: (line) => onLine(line as ReplyLine),
    }),
  );

/** Follows everything that goes on in the background, until the connection ends. */
export const followNews = (zone: string, signal: AbortSignal, onNews: (news: News) => void) =>
  withSession((session) =>
    readLines(session, `${V1}/live?${new URLSearchParams({ zone })}`, {
      signal,
      quietMs: FEED_QUIET_MS,
      onLine: (line) => onNews(line as News),
    }),
  );

/** Starts an upload, or finds out how much of the same file the backend has already. */
export const beginUpload = (saveId: string, file: File, signal: AbortSignal) =>
  withSession((session) =>
    request<Upload>(session, `${V1}/uploads`, {
      method: 'POST',
      body: { save_id: saveId, name: file.name, size: file.size, modified_at: file.lastModified },
      signal,
    }),
  );

export const sendPiece = (id: string, start: number, piece: Blob, signal: AbortSignal) =>
  withSession((session) =>
    request<Upload>(session, `${V1}/uploads/${id}/piece?start=${start}`, {
      method: 'PUT',
      body: piece,
      signal,
      timeoutMs: PIECE_TIMEOUT_MS,
    }),
  );
