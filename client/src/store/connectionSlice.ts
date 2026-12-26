import { createSlice, isRejectedWithValue, type PayloadAction } from '@reduxjs/toolkit';
import { lumiApi } from '@/api/lumiApi';
import { loadSession } from '@/api/session';
import type { Failure } from '@/types/failure';

interface ConnectionState {
  /** The address in use, or the last one used. The session is deliberately not here. */
  address: string;
  isSignedIn: boolean;
  /** Why the backend no longer accepts the session. */
  refusal: 'token_rejected' | 'session_expired' | null;
  /** Failed health checks in a row. */
  failedChecks: number;
  /** When the backend last became reachable, in milliseconds. */
  reachableSince: number | null;
}

export type ConnectionStatus =
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'token_rejected'
  | 'session_expired'
  | 'unreachable';

const connectionSlice = createSlice({
  name: 'connection',
  initialState: (): ConnectionState => {
    const saved = loadSession();
    return {
      address: saved?.address ?? 'http://127.0.0.1:8000',
      isSignedIn: saved !== null,
      refusal: null,
      failedChecks: 0,
      reachableSince: null,
    };
  },
  reducers: {
    connected: (state, action: PayloadAction<string>) => ({
      ...state,
      address: action.payload,
      isSignedIn: true,
      refusal: null,
      failedChecks: 0,
      reachableSince: null,
    }),
    disconnected: (state) => {
      state.isSignedIn = false;
    },
  },
  extraReducers: (builder) => {
    builder
      .addMatcher(lumiApi.endpoints.getHealth.matchFulfilled, (state, action) => {
        if (state.failedChecks > 0 || state.reachableSince === null) {
          state.reachableSince = action.meta.fulfilledTimeStamp;
        }
        state.failedChecks = 0;
      })
      .addMatcher(lumiApi.endpoints.getStatus.matchFulfilled, (state) => {
        state.refusal = null;
      })
      .addMatcher(lumiApi.endpoints.getHealth.matchRejected, (state, action) => {
        const kind = action.payload?.kind;
        if (kind && kind !== 'cancelled') state.failedChecks += 1;
      })
      .addMatcher(isRejectedWithValue, (state, action) => {
        const { kind } = action.payload as Failure;
        if (kind === 'token_rejected' || kind === 'session_expired') state.refusal = kind;
      });
  },
  selectors: {
    selectConnectionStatus: (state): ConnectionStatus => {
      // One failed check can be a restart. Only a second one, or none ever succeeding, is a problem.
      if (state.failedChecks > 1) return 'unreachable';
      if (state.failedChecks === 1) {
        return state.reachableSince === null ? 'unreachable' : 'reconnecting';
      }
      if (state.refusal) return state.refusal;
      return state.reachableSince === null ? 'connecting' : 'connected';
    },
  },
});

export const { connected, disconnected } = connectionSlice.actions;
export const { selectConnectionStatus } = connectionSlice.selectors;
export const connectionReducer = connectionSlice.reducer;
