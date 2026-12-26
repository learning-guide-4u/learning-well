import { createApi, type BaseQueryFn } from '@reduxjs/toolkit/query/react';
import type {
  SessionResponse,
  Setting,
  SettingsChanges,
  SettingsResponse,
  Status,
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

/** Every backend call that the screens use, with its results cached. */
export const lumiApi = createApi({
  reducerPath: 'lumiApi',
  baseQuery,
  tagTypes: ['Status', 'Settings'],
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
  }),
});

export const {
  useGetHealthQuery,
  useGetStatusQuery,
  useGetSettingsQuery,
  useUpdateSettingsMutation,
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
