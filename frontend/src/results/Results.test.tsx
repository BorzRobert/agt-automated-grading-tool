import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { zipSync, strToU8 } from 'fflate';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { isSafeDebugPath, readBatchResults, ResultsFormatError } from './resultsData';
import * as storage from './resultsStorage';

vi.mock('./resultsStorage', () => ({
  saveResultsZip: vi.fn(async () => true),
  loadResultsZip: vi.fn(async () => null),
  clearResultsZip: vi.fn(async () => {}),
  subscribeToResultsChanges: vi.fn(() => () => {}),
}));

const question = (
  number: number,
  selected: string[],
  correct: string[] | null,
  isCorrect: boolean | null,
  confidences: Record<string, number>,
) => ({ question: number, selected, correct_answers: correct, is_correct: isCorrect, confidences });

const payload = {
  schema_version: 1,
  generated_at: '2026-01-02T10:00:00Z',
  fill_threshold: 0.5,
  answer_key: { '1': ['A'], '2': ['B', 'C'], '3': ['D'] },
  candidates: [
    {
      candidate: 'ana.jpg',
      grade: 33.3333,
      correct_count: 1,
      total_questions: 3,
      debug_image: 'debug_results/ana.jpg',
      per_question: [
        question(1, ['A'], ['A'], true, { A: 0.91, B: 0.02 }),
        question(2, ['B'], ['B', 'C'], false, { A: 0.01, B: 0.77, C: 0.12 }),
        question(3, [], ['D'], false, { C: 0.03, D: 0.05 }),
      ],
    },
    {
      candidate: 'bob.jpg',
      grade: 100,
      correct_count: 3,
      total_questions: 3,
      debug_image: null,
      per_question: [question(1, ['A'], ['A'], true, { A: 0.9 })],
    },
  ],
  failed_images: [{ filename: 'bad.jpg', reason: 'grid not found' }],
};

const makeZip = (results: unknown = payload) =>
  zipSync({
    'Grades.xlsx': strToU8('xlsx'),
    'results.json': strToU8(JSON.stringify(results)),
    'debug_results/ana.jpg': new Uint8Array([1, 2, 3]),
  });

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

describe('Results viewer', () => {
  beforeEach(() => {
    vi.mocked(storage.loadResultsZip).mockResolvedValue(null);
  });

  it('hides the Results tab and redirects to the upload form when there is no batch', async () => {
    renderAt('/results');

    expect(await screen.findByLabelText(/fill threshold/i)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^results$/i })).not.toBeInTheDocument();
  });

  it('shows the Results tab and the stored batch, including per-option fill percentages', async () => {
    vi.mocked(storage.loadResultsZip).mockResolvedValue(makeZip());
    const user = userEvent.setup();
    renderAt('/');

    await user.click(await screen.findByRole('link', { name: /^results$/i }));

    const stats = screen.getByLabelText('Batch summary');
    expect(within(stats).getByText('Candidates').nextSibling).toHaveTextContent('2');
    expect(within(stats).getByText('Average').nextSibling).toHaveTextContent('66.7%');
    expect(screen.getByText(/bad\.jpg: grid not found/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /ana\.jpg/ }));
    expect(screen.getByText('Correct')).toBeInTheDocument();
    expect(screen.getByText('Incorrect')).toBeInTheDocument();
    expect(screen.getByText('Unanswered')).toBeInTheDocument();
    expect(screen.getByText(/Selected: B · Correct: B, C/)).toBeInTheDocument();
    const options = screen.getByRole('list', { name: /question 2/i });
    expect(within(options).getByText('77%')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /view debug image/i })).toBeInTheDocument();
  });

  it('filters and sorts candidates', async () => {
    vi.mocked(storage.loadResultsZip).mockResolvedValue(makeZip());
    const user = userEvent.setup();
    renderAt('/results');

    const names = () => screen.getAllByRole('button', { name: /\.jpg/ }).map((b) => b.textContent);
    await waitFor(() => expect(names()).toHaveLength(2));
    expect(names()[0]).toContain('bob.jpg');

    await user.selectOptions(screen.getByLabelText(/sort by/i), 'grade-asc');
    expect(names()[0]).toContain('ana.jpg');

    await user.selectOptions(screen.getByLabelText(/^show$/i), 'unanswered');
    expect(names()).toHaveLength(1);

    await user.type(screen.getByLabelText(/search candidate/i), 'zzz');
    expect(screen.getByText('Showing 0 of 2')).toBeInTheDocument();
  });

  it('shows partial credit and points when the batch used partial scoring', async () => {
    const partialPayload = {
      ...payload,
      scoring: { mode: 'partial', wrong_penalty: 0.5, points_per_question: 1, points: {} },
      candidates: [
        {
          candidate: 'ana.jpg',
          grade: 75,
          correct_count: 1,
          total_questions: 2,
          awarded_points: 1.5,
          max_points: 2,
          debug_image: null,
          per_question: [
            { ...question(1, ['A'], ['A'], true, { A: 0.9 }), awarded_points: 1, max_points: 1 },
            { ...question(2, ['B'], ['B', 'C'], false, { B: 0.8, C: 0.0 }), awarded_points: 0.5, max_points: 1 },
          ],
        },
      ],
    };
    vi.mocked(storage.loadResultsZip).mockResolvedValue(makeZip(partialPayload));
    const user = userEvent.setup();
    renderAt('/results');

    await user.click(await screen.findByRole('button', { name: /ana\.jpg/ }));

    expect(screen.getByText(/1\.5\/2 pts/)).toBeInTheDocument();
    expect(screen.getByText('Partially correct')).toBeInTheDocument();
    expect(screen.getByText('0.5 / 1 pts')).toBeInTheDocument();
    expect(screen.getByText(/1 partially correct/)).toBeInTheDocument();
  });

  it('clearing the results removes the tab and leaves the page', async () => {
    vi.mocked(storage.loadResultsZip).mockResolvedValue(makeZip());
    const user = userEvent.setup();
    renderAt('/results');

    await user.click(await screen.findByRole('button', { name: /clear results/i }));

    expect(await screen.findByLabelText(/fill threshold/i)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^results$/i })).not.toBeInTheDocument();
    expect(storage.clearResultsZip).toHaveBeenCalled();
  });
});

describe('Results parsing', () => {
  it('rejects archives without results.json or with another schema version', () => {
    expect(() => readBatchResults(zipSync({ 'Grades.xlsx': strToU8('x') }))).toThrow(ResultsFormatError);
    expect(() => readBatchResults(makeZip({ ...payload, schema_version: 99 }))).toThrow(/different version/);
  });

  it('only accepts plain debug image paths', () => {
    expect(isSafeDebugPath('debug_results/a.jpg')).toBe(true);
    for (const bad of ['../debug_results/a.jpg', 'debug_results/../x', '/etc/passwd', 'debug_results\\a.jpg', 'other/a.jpg']) {
      expect(isSafeDebugPath(bad)).toBe(false);
    }

    const tampered = { ...payload, candidates: [{ ...payload.candidates[0], debug_image: 'debug_results/../secret' }] };
    expect(readBatchResults(makeZip(tampered)).candidates[0].debugImage).toBeNull();
  });
});
