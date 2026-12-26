import { render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import { App } from '@/app/App';

test('shows the application name', () => {
  render(<App />);

  expect(screen.getByRole('heading', { name: 'Lumi' })).toBeInTheDocument();
});
