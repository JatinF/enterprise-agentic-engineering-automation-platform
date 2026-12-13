import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import App from './App';

describe('SiliconForge AI Console', () => {
  it('renders canonical project title and navigation tabs', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ status: 'healthy', agents: [], summary: null, entries: [] }),
      }),
    );

    render(<App />);
    expect(screen.getByText('SiliconForge AI')).toBeTruthy();
    expect(screen.getByText('Orchestration')).toBeTruthy();
    expect(screen.getByText('Hardware Fleet')).toBeTruthy();
    expect(screen.getByText('Knowledge RAG')).toBeTruthy();
  });
});
