import { createApi, type BaseQueryFn } from '@reduxjs/toolkit/query/react';
import type {
  ListQuery,
  LumiRecord,
  Note,
  Project,
  RecordPage,
  SessionResponse,
  Setting,
  SettingsChanges,
  SettingsResponse,
  Status,
  Task,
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
  const session = loadSession();
  if (!session) {
    return {
      error: {
        kind: 'token_rejected',
        title: 'Lumi is not connected.',
        message: 'Enter the address and token again.',
        fields: [],
        runId: null,
      },
    };
  }
  if (Date.now() >= session.renewAt) void renew(session);
  const result = await request<unknown>(session, path, { ...options, signal });
  return 'failure' in result ? { error: result.failure } : { data: result.data };
};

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

const RECORDS = '/api/v1/records';

export interface RecordUpdate {
  id: string;
  /** New for each save, and the same when that save is sent again. */
  saveId: string;
  /** The version that the user started from. */
  baseVersion: number;
  changes: object;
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
  tagTypes: ['Status', 'Settings', 'Records', 'Record'],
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
      transformResponse: (response: SettingsResponse) => response.settings,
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
      query: ({ id, saveId, baseVersion, changes }) => ({
        path: `${RECORDS}/${id}`,
        method: 'PATCH',
        body: { save_id: saveId, base_version: baseVersion, changes },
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
