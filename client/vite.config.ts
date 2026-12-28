import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import type { Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

/** Tells the browser to block every request that does not go to this computer. */
function localOnly(): Plugin {
  let isDevelopment = false;
  return {
    name: 'local-only',
    configResolved: (config) => {
      isDevelopment = config.command === 'serve';
    },
    transformIndexHtml: () => {
      // The development server needs inline scripts, inline styles and a socket for live updates.
      const inline = isDevelopment ? " 'unsafe-inline'" : '';
      const socket = isDevelopment ? ' ws://127.0.0.1:*' : '';
      const content = [
        "default-src 'self'",
        `script-src 'self'${inline}`,
        `style-src 'self'${inline}`,
        "img-src 'self' data:",
        `connect-src 'self' http://127.0.0.1:* http://localhost:*${socket}`,
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'none'",
      ].join('; ');
      return [
        {
          tag: 'meta',
          attrs: { 'http-equiv': 'Content-Security-Policy', content },
          injectTo: 'head-prepend',
        },
      ];
    },
  };
}

export default defineConfig({
  plugins: [react(), localOnly()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
  preview: { host: '127.0.0.1', port: 5173, strictPort: true },
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.{ts,tsx}'],
    setupFiles: ['./tests/setup.ts'],
    testTimeout: 20_000, // A busy computer can need more than the usual 5 seconds.
  },
});
