import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { App } from './App';

describe('App', () => {
  it('renders the French development shell', () => {
    render(<App />);

    expect(screen.getByRole('heading', { name: 'DASSO' })).toBeInTheDocument();
    expect(
      screen.getByText('Application en cours de développement.'),
    ).toBeInTheDocument();
  });
});
