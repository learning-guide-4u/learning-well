import { Fragment, StrictMode } from 'react';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Provider } from 'react-redux';
import { MemoryRouter } from 'react-router';
import { App } from '@/app/App';
import { createStore } from '@/store/store';

/** Shows the whole app, as after opening a new tab. */
export function renderApp(path = '/', isStrict = false) {
  const store = createStore();
  const Mode = isStrict ? StrictMode : Fragment; // Strict mode runs each effect twice.
  const view = render(
    <Mode>
      <Provider store={store}>
        <MemoryRouter initialEntries={[path]}>
          <App />
        </MemoryRouter>
      </Provider>
    </Mode>,
  );
  return { ...view, store, user: userEvent.setup() };
}
