import { createApi, type BaseQueryFn } from '@reduxjs/toolkit/query/react';
import type {
  AllowedFolder,
  CalendarPage,
  CalendarRange,
  EventChanges,
  Listing,
  ListQuery,
  LumiRecord,
  Note,
  Outcome,
  Phrase,
  Project,
  RecordPage,
  Scope,
  SessionResponse,
  Setting,
  SettingsChanges,
  SettingsResponse,
  Shift,
  Status,
  Task,
  TextFile,
  Trash,
  Version,
} from '@/types/api';
import type { Failure } from '@/types/failure';
import type { Connection, SignInLink } from '@/utils/connection';
import { request, type RequestOptions, type Result } from './request';
import { loadSession, saveSession, toSession, type Session } from './session';

const CONNECT_TIMEOUT_MS = 8_000;
const HEALTH_TIMEOUT_MS = 5_000;

type Call = Pick<RequestOptions, 'method' | 'body' | 'timeoutMs'> & { path: `/${string}` };

const baseQuery: BaseQueryFn<Call, unknown, Failure> = async ({ path, ...options }, { signal }) => {
  const result = await withSession((session) =>
    request<unknown>(session, path, { ...options, signal }),
  );
  return 'failure' in result ? { error: result.failure } : { data: result.data };
};

/** Makes a call with the session of this tab. */
export async function withSession<T>(
  call: (session: Session) => Promise<Result<T>>,
): Promise<Result<T>> {
  const session = loadSession();
  if (!session) {
    return {
      failure: {
        kind: 'token_rejected',
        title: 'Lumi is not connected.',
        message: 'Enter the address and token again.',
        fields: [],
        runId: null,
      },
    };
  }
  if (Date.now() >= session.renewAt) void renew(session);
  return call(session);
}

let isRenewing = false;

/** Exchanges the session for a newer one in the background. If this fails, the next call tries again. */
async function renew(session: Session): Promise<void> {
  if (isRenewing) return;
  isRenewing = true;
  const result = await request<SessionResponse>(session, '/api/v1/session/renew', {
    method: 'POST',
  });
  isRenewing = false;
  // The user may have signed out or changed the backend in the meantime.
  if ('data' in result && loadSession()?.token === session.token) {
    saveSession(toSession(session.address, result.data));
  }
}

/** Settings that have a screen of their own. */
const ELSEWHERE = ['paused_jobs', 'default_model', 'fallback_models', 'rules', 'dry_run'];

const RECORDS = '/api/v1/records';
const CALENDAR = '/api/v1/calendar';

export interface RecordUpdate {
  id: string;
  /** New for each save, and the same when that save is sent again. */
  saveId: string;
  /** The version that the user started from. */
  baseVersion: number;
  changes: object;
  /** What the user calls this version. */
  remark?: string;
}

export interface EventUpdate extends Omit<RecordUpdate, 'changes' | 'remark'> {
  /** The time that the user chose, named by the day of its calendar item. */
  day: string;
  scope: Scope;
  action: 'change' | 'delete' | 'undo';
  changes: EventChanges;
  /** Save nothing, and only tell what would happen. */
  preview?: boolean;
}

function listPath(kind: LumiRecord['kind'], query: ListQuery): `/${string}` {
  const values = new URLSearchParams({ kind });
  for (const [name, value] of Object.entries(query)) {
    if (value !== undefined) values.set(name, String(value));
  }
  return `${RECORDS}?${values}`;
}

const toRecord = (response: { record: LumiRecord }) => response.record;

/** After a change, everything that shows records is loaded again. */
const refreshRecords = (_: unknown, error: unknown) =>
  error ? [] : (['Records', 'Record'] as const);

/** Every backend call that the screens use, with its results cached. */
export const lumiApi = createApi({
  reducerPath: 'lumiApi',
  baseQuery,
  tagTypes: [
    'Status',
    'Settings',
    'Records',
    'Record',
    'Files',
    'Work',
    'Messages',
    'Models',
    'Usage',
    'Documents',
    'Contradictions',
    'Quality',
    'Runs',
    'Memories',
    'Safety',
    'Approvals',
    'Rules',
    'Extensions',
    'FlowRuns',
    'Tests',
  ],
  endpoints: (build) => ({
    /** Cheap and not recorded by the backend, so it can be called often. */
    getHealth: build.query<{ status: string }, void>({
      query: () => ({ path: '/health', timeoutMs: HEALTH_TIMEOUT_MS }),
    }),
    getStatus: build.query<Status, void>({
      query: () => ({ path: '/api/v1/status' }),
      providesTags: ['Status'],
    }),
    getSettings: build.query<Setting[], void>({
      query: () => ({ path: '/api/v1/settings' }),
      transformResponse: (response: SettingsResponse) =>
        response.settings.filter(({ name }) => !ELSEWHERE.includes(name)),
      providesTags: ['Settings'],
    }),
    updateSettings: build.mutation<Setting[], SettingsChanges>({
      query: (changes) => ({ path: '/api/v1/settings', method: 'PATCH', body: { changes } }),
      transformResponse: (response: SettingsResponse) => response.settings,
      invalidatesTags: (_, error) => (error ? [] : ['Status', 'Settings']),
    }),
    getTasks: build.query<RecordPage<Task>, ListQuery>({
      query: (query) => ({ path: listPath('task', query) }),
      providesTags: ['Records'],
    }),
    getProjects: build.query<Project[], void>({
      query: () => ({
        path: listPath('project', { sort: 'title', descending: false, limit: 200 }),
      }),
      transformResponse: (page: RecordPage<Project>) => page.items.map(({ record }) => record),
      providesTags: ['Records'],
    }),
    getTask: build.query<Task, string>({
      query: (id) => ({ path: `${RECORDS}/${encodeURIComponent(id)}` }),
      transformResponse: (response: { record: Task }) => response.record,
      providesTags: ['Record'],
    }),
    getNotes: build.query<RecordPage<Note>, ListQuery>({
      query: (query) => ({ path: listPath('note', query) }),
      providesTags: ['Records'],
    }),
    getNote: build.query<Note, string>({
      query: (id) => ({ path: `${RECORDS}/${encodeURIComponent(id)}` }),
      transformResponse: (response: { record: Note }) => response.record,
      providesTags: ['Record'],
    }),
    /** Quick saves are shown as one version, unless every save is wanted. */
    getVersions: build.query<Version[], { id: string; everySave: boolean }>({
      query: ({ id, everySave }) => ({
        path: `${RECORDS}/${encodeURIComponent(id)}/versions?every_save=${everySave}`,
      }),
      transformResponse: (response: { versions: Version[] }) => response.versions,
      providesTags: ['Record'],
    }),
    /** An old version never changes, so it is loaded only once. */
    getNoteVersion: build.query<Note, { id: string; number: number }>({
      query: ({ id, number }) => ({
        path: `${RECORDS}/${encodeURIComponent(id)}/versions/${number}`,
      }),
      transformResponse: (response: { record: Note }) => response.record,
    }),
    restoreVersion: build.mutation<
      LumiRecord,
      { id: string; number: number; saveId: string; baseVersion: number }
    >({
      query: ({ id, number, saveId, baseVersion }) => ({
        path: `${RECORDS}/${id}/versions/${number}/restore`,
        method: 'POST',
        body: { save_id: saveId, base_version: baseVersion },
      }),
      transformResponse: toRecord,
      invalidatesTags: refreshRecords,
    }),
    /** Everything that takes place on some days, with repeats filled in and clashes marked. */
    getCalendar: build.query<CalendarPage, CalendarRange>({
      query: (range) => ({ path: `${CALENDAR}?${new URLSearchParams({ ...range })}` }),
      providesTags: ['Records'],
    }),
    /** When a clock change next moves an event for the user, after the given time of it. */
    getShift: build.query<Shift | null, { id: string; day: string; zone: string }>({
      query: ({ id, day, zone }) => ({
        path: `${CALENDAR}/${encodeURIComponent(id)}?${new URLSearchParams({ day, zone })}`,
      }),
      transformResponse: (response: { shift: Shift | null }) => response.shift,
      providesTags: ['Records'],
    }),
    /** Not saved, so that the user can check it first. */
    understand: build.mutation<Phrase, { text: string; zone: string }>({
      query: (body) => ({ path: `${CALENDAR}/phrase`, method: 'POST', body }),
    }),
    createEvent: build.mutation<
      Outcome,
      { saveId: string; event: EventChanges; preview?: boolean }
    >({
      query: ({ saveId, event, preview = false }) => ({
        path: CALENDAR,
        method: 'POST',
        body: { save_id: saveId, event, preview },
      }),
      invalidatesTags: (_, error, { preview }) => (error || preview ? [] : ['Records']),
    }),
    changeEvent: build.mutation<Outcome, EventUpdate>({
      query: ({ id, saveId, baseVersion, preview = false, ...body }) => ({
        path: `${CALENDAR}/${id}`,
        method: 'PATCH',
        body: { save_id: saveId, base_version: baseVersion, preview, ...body },
      }),
      invalidatesTags: (_, error, { preview }) => (error || preview ? [] : ['Records']),
    }),
    getFolders: build.query<AllowedFolder[], void>({
      query: () => ({ path: '/api/v1/folders' }),
      transformResponse: (response: { folders: AllowedFolder[] }) => response.folders,
      providesTags: ['Files'],
    }),
    /** Allows a new folder, or changes what Lumi may do in one. */
    allowFolder: build.mutation<AllowedFolder, { path: string; can_write: boolean }>({
      query: (body) => ({ path: '/api/v1/folders', method: 'POST', body }),
      invalidatesTags: (_, error) => (error ? [] : ['Files']),
    }),
    removeFolder: build.mutation<void, string>({
      query: (id) => ({ path: `/api/v1/folders/${id}`, method: 'DELETE' }),
      invalidatesTags: (_, error) => (error ? [] : ['Files']),
    }),
    getFiles: build.query<Listing, string>({
      query: (path) => ({ path: `/api/v1/files?${new URLSearchParams({ path })}` }),
      providesTags: ['Files'],
    }),
    /** Never kept, because the file can change at any time and its text is private. */
    getText: build.query<TextFile, string>({
      query: (path) => ({ path: `/api/v1/files/text?${new URLSearchParams({ path })}` }),
      keepUnusedDataFor: 0,
    }),
    writeText: build.mutation<
      TextFile,
      { path: string; text: string; base_version: string | null }
    >({
      query: (body) => ({ path: '/api/v1/files/text', method: 'PUT', body }),
      invalidatesTags: (_, error) => (error ? [] : ['Files']),
    }),
    getTrash: build.query<Trash, void>({
      query: () => ({ path: '/api/v1/trash' }),
      providesTags: ['Records'],
    }),
    /** How many tasks belong to a project. */
    countLinked: build.query<number, string>({
      query: (id) => ({ path: `${RECORDS}/${id}/linked` }),
      transformResponse: (response: { count: number }) => response.count,
    }),
    createRecord: build.mutation<LumiRecord, { saveId: string; record: object }>({
      query: ({ saveId, record }) => ({
        path: RECORDS,
        method: 'POST',
        body: { save_id: saveId, record },
      }),
      transformResponse: toRecord,
      invalidatesTags: refreshRecords,
    }),
    updateRecord: build.mutation<LumiRecord, RecordUpdate>({
      query: ({ id, saveId, baseVersion, changes, remark }) => ({
        path: `${RECORDS}/${id}`,
        method: 'PATCH',
        body: { save_id: saveId, base_version: baseVersion, changes, remark },
      }),
      transformResponse: toRecord,
      invalidatesTags: refreshRecords,
    }),
    deleteRecord: build.mutation<void, string>({
      query: (id) => ({ path: `${RECORDS}/${id}`, method: 'DELETE' }),
      // Not the open item itself, because it can no longer be loaded.
      invalidatesTags: (_, error) => (error ? [] : ['Records']),
    }),
    restoreRecord: build.mutation<LumiRecord, string>({
      query: (id) => ({ path: `${RECORDS}/${id}/restore`, method: 'POST' }),
      transformResponse: toRecord,
      invalidatesTags: refreshRecords,
    }),
  }),
});

export const {
  useGetHealthQuery,
  useGetStatusQuery,
  useGetSettingsQuery,
  useUpdateSettingsMutation,
  useGetTasksQuery,
  useGetProjectsQuery,
  useGetTaskQuery,
  useGetNotesQuery,
  useGetNoteQuery,
  useGetVersionsQuery,
  useGetNoteVersionQuery,
  useRestoreVersionMutation,
  useGetCalendarQuery,
  useGetShiftQuery,
  useUnderstandMutation,
  useCreateEventMutation,
  useChangeEventMutation,
  useGetFoldersQuery,
  useAllowFolderMutation,
  useRemoveFolderMutation,
  useGetFilesQuery,
  useGetTextQuery,
  useWriteTextMutation,
  useGetTrashQuery,
  useLazyCountLinkedQuery,
  useCreateRecordMutation,
  useUpdateRecordMutation,
  useDeleteRecordMutation,
  useRestoreRecordMutation,
} = lumiApi;

/** Exchanges the API token for a session. */
export function signIn({ address, token }: Connection, signal?: AbortSignal) {
  return startSession(address, '/api/v1/session', { api_token: token }, signal);
}

/** Exchanges the code from a sign-in link for a session. */
export function signInWithLink({ address, code }: SignInLink) {
  return startSession(address, '/api/v1/session/link', { code });
}

/** Not a cached call, because its input is secret and would then be stored in the Redux store. */
async function startSession(
  address: string,
  path: `/${string}`,
  body: unknown,
  signal?: AbortSignal,
): Promise<Result<Session>> {
  const result = await request<SessionResponse>({ address }, path, {
    method: 'POST',
    body,
    signal,
    timeoutMs: CONNECT_TIMEOUT_MS,
  });
  return 'failure' in result ? result : { data: toSession(address, result.data) };
}
