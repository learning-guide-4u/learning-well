import { configureStore } from '@reduxjs/toolkit';
import { setupListeners } from '@reduxjs/toolkit/query';
import { useDispatch, useSelector } from 'react-redux';
import { lumiApi } from '@/api/lumiApi';
import { forgetSession, saveSession, type Session } from '@/api/session';
import { connected, connectionReducer, disconnected } from './connectionSlice';

export function createStore() {
  const store = configureStore({
    reducer: { connection: connectionReducer, [lumiApi.reducerPath]: lumiApi.reducer },
    middleware: (getDefault) => getDefault().concat(lumiApi.middleware),
  });
  setupListeners(store.dispatch); // Lets queries refresh when the user returns to the window.
  return store;
}

type Store = ReturnType<typeof createStore>;
type Dispatch = Store['dispatch'];

export const useAppDispatch = useDispatch.withTypes<Dispatch>();
export const useAppSelector = useSelector.withTypes<ReturnType<Store['getState']>>();

export const connect = (session: Session) => (dispatch: Dispatch) => {
  saveSession(session);
  dispatch(lumiApi.util.resetApiState()); // Data from another backend must not be shown.
  dispatch(connected(session.address));
};

export const disconnect = () => (dispatch: Dispatch) => {
  forgetSession();
  dispatch(disconnected());
  dispatch(lumiApi.util.resetApiState());
};
