import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { BrowserRouter } from 'react-router';
import { App } from '@/app/App';
import { createStore } from '@/store/store';
import { startTheme } from '@/utils/theme';
import '@/styles/global.scss';

const root = document.getElementById('root');
if (!root) throw new Error('Missing #root element');

startTheme();
createRoot(root).render(
  <StrictMode>
    <Provider store={createStore()}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </Provider>
  </StrictMode>,
);
