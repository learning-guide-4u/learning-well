import { saveSession } from '@/api/session';
import { renderApp } from './renderApp';
import { BACKEND, SESSION_TOKEN } from './server';

/** Shows the app as after reloading a tab that is already connected. */
export function renderSignedIn(path = '/', renewAt = Date.now() + 60_000) {
  saveSession({ address: BACKEND, token: SESSION_TOKEN, renewAt });
  return renderApp(path);
}
