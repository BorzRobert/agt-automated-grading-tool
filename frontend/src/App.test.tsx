import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import App from './App';
import * as api from './api';
import { TemplateGenerator } from './components/TemplateGenerator';
import { UploadForm } from './components/UploadForm';

const makeFile = (name: string, type: string, content = 'x') => new File([content], name, { type });

const dropFiles = (zone: HTMLElement, files: File[]) => {
  const dataTransfer = { files, types: ['Files'] };
  fireEvent.dragEnter(zone, { dataTransfer });
  fireEvent.drop(zone, { dataTransfer });
};

describe('App routing', () => {
  it('renders the tutorial page on the /guide route and includes navigation to the grading page', async () => {
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/guide']}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole('heading', { name: /how to use the grading tool/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /upload form/i })).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /upload form/i }));
    expect(screen.getByLabelText(/fill threshold/i)).toBeInTheDocument();
  });

  it('toggles the compact menu and closes it after choosing a page', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <App />
      </MemoryRouter>,
    );

    const toggle = screen.getByRole('button', { name: /menu/i });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');

    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');

    await user.click(screen.getByRole('link', { name: /how to use/i }));
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
  });

  it('prefills the fill threshold with 0.5', () => {
    render(
      <MemoryRouter>
        <UploadForm />
      </MemoryRouter>,
    );

    expect(screen.getByLabelText(/fill threshold/i)).toHaveValue(0.5);
  });

  it('renders the blank template generator on its own route', () => {
    render(
      <MemoryRouter initialEntries={['/template']}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole('heading', { name: /generate a blank template/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /blank template/i })).toHaveClass('active');
    expect(screen.getByRole('link', { name: /upload form/i })).not.toHaveClass('active');
    expect(screen.queryByLabelText(/fill threshold/i)).not.toBeInTheDocument();
  });
});

describe('Upload drop zones', () => {
  const renderForm = () => {
    render(
      <MemoryRouter>
        <UploadForm />
      </MemoryRouter>,
    );
    return {
      imagesZone: screen.getByRole('button', { name: /exam images/i }),
      imagesInput: screen.getByTestId('exam-images-input'),
      configZone: screen.getByRole('button', { name: /configuration/i }),
      configInput: screen.getByTestId('config-file-input'),
    };
  };

  it('accepts several images by drop and by picker, adds incrementally and ignores duplicates', async () => {
    const user = userEvent.setup();
    const { imagesZone, imagesInput } = renderForm();
    const a = makeFile('a.png', 'image/png');
    const b = makeFile('b.jpg', 'image/jpeg');

    dropFiles(imagesZone, [a, b]);
    expect(screen.getByText('2 files selected')).toBeInTheDocument();

    await user.upload(imagesInput, [a, makeFile('c.png', 'image/png')]);
    expect(screen.getByText('3 files selected')).toBeInTheDocument();
    expect(screen.getByText(/1 duplicate file\(s\) were ignored/i)).toBeInTheDocument();
  });

  it('removes single images and clears all', async () => {
    const user = userEvent.setup();
    const { imagesZone } = renderForm();
    dropFiles(imagesZone, [makeFile('a.png', 'image/png'), makeFile('b.png', 'image/png')]);

    await user.click(screen.getByRole('button', { name: 'Remove a.png' }));
    expect(screen.getByText('1 file selected')).toBeInTheDocument();
    expect(screen.queryByText('a.png')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /clear all/i }));
    expect(screen.queryByText(/files? selected/i)).not.toBeInTheDocument();
  });

  it('rejects non-image files dropped on the images zone', () => {
    const { imagesZone } = renderForm();
    dropFiles(imagesZone, [makeFile('notes.txt', 'text/plain')]);

    expect(screen.getByText(/not accepted.*notes\.txt/i)).toBeInTheDocument();
    expect(screen.queryByText(/files? selected/i)).not.toBeInTheDocument();
  });

  it('keeps only one config file, replacing the previous one', () => {
    const { configZone } = renderForm();
    dropFiles(configZone, [makeFile('first.json', 'application/json')]);
    expect(screen.getByText('first.json')).toBeInTheDocument();

    dropFiles(configZone, [makeFile('second.json', 'application/json')]);
    expect(screen.queryByText('first.json')).not.toBeInTheDocument();
    expect(screen.getByText('second.json')).toBeInTheDocument();

    dropFiles(configZone, [makeFile('x.json', 'application/json'), makeFile('y.json', 'application/json')]);
    expect(screen.getByText('x.json')).toBeInTheDocument();
    expect(screen.queryByText('y.json')).not.toBeInTheDocument();
    expect(screen.getByText(/only one file is allowed/i)).toBeInTheDocument();
  });

  it('rejects non-JSON config files and keeps the existing one', () => {
    const { configZone } = renderForm();
    dropFiles(configZone, [makeFile('ok.json', 'application/json')]);
    dropFiles(configZone, [makeFile('pic.png', 'image/png')]);

    expect(screen.getByText(/not accepted.*pic\.png/i)).toBeInTheDocument();
    expect(screen.getByText('ok.json')).toBeInTheDocument();
  });

  it('opens the file picker with Enter and Space', async () => {
    const user = userEvent.setup();
    const { imagesZone, imagesInput } = renderForm();
    const click = vi.spyOn(imagesInput, 'click').mockImplementation(() => {});

    imagesZone.focus();
    await user.keyboard('{Enter}');
    await user.keyboard(' ');
    expect(click).toHaveBeenCalledTimes(2);
  });

  it('keeps Grade Exam disabled and explains what is missing until both inputs are added', () => {
    const { imagesZone, configZone } = renderForm();
    const button = screen.getByRole('button', { name: /grade exam/i });

    expect(button).toBeDisabled();
    expect(screen.getByText(/add exam images and a configuration file/i)).toBeInTheDocument();

    dropFiles(imagesZone, [makeFile('a.png', 'image/png')]);
    expect(button).toBeDisabled();
    expect(screen.getByText(/add a configuration \(\.json\) file to continue/i)).toBeInTheDocument();

    dropFiles(configZone, [makeFile('c.json', 'application/json')]);
    expect(button).toBeEnabled();
    expect(screen.getByText('Ready to grade 1 image with c.json.')).toBeInTheDocument();
  });
});

describe('Upload scoring options', () => {
  afterEach(() => vi.restoreAllMocks());

  const submitWithFiles = async (user: ReturnType<typeof userEvent.setup>) => {
    dropFiles(screen.getByRole('button', { name: /exam images/i }), [makeFile('a.png', 'image/png')]);
    dropFiles(screen.getByRole('button', { name: /configuration/i }), [makeFile('c.json', 'application/json')]);
    await user.click(screen.getByRole('button', { name: /grade exam/i }));
  };

  const renderForm = () =>
    render(
      <MemoryRouter>
        <UploadForm />
      </MemoryRouter>,
    );

  it('sends no scoring fields when nothing was changed', async () => {
    const spy = vi.spyOn(api, 'startGradeJob').mockRejectedValue(new Error('stop'));
    const user = userEvent.setup();
    renderForm();

    await submitWithFiles(user);
    expect(spy).toHaveBeenCalledWith(expect.any(Array), expect.any(File), 0.5, {});
  });

  it('hides the partial-points options until the checkbox is ticked', async () => {
    const user = userEvent.setup();
    renderForm();

    const checkbox = screen.getByRole('checkbox', { name: /award partial points/i });
    expect(checkbox).not.toBeChecked();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/points per question/i)).not.toBeInTheDocument();

    await user.click(checkbox);
    expect(screen.getByRole('radio', { name: /strict/i })).toBeChecked();
    expect(screen.getByLabelText(/points per question/i)).toHaveValue(1);

    await user.click(checkbox);
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });

  it('sends the partial scoring options once the checkbox is ticked', async () => {
    const spy = vi.spyOn(api, 'startGradeJob').mockRejectedValue(new Error('stop'));
    const user = userEvent.setup();
    renderForm();

    await user.click(screen.getByRole('checkbox', { name: /award partial points/i }));
    await user.click(screen.getByRole('radio', { name: /lenient/i }));
    await user.clear(screen.getByLabelText(/points per question/i));
    await user.type(screen.getByLabelText(/points per question/i), '2');
    await submitWithFiles(user);

    expect(spy).toHaveBeenCalledWith(expect.any(Array), expect.any(File), 0.5, {
      mode: 'partial',
      wrongPenalty: 0.5,
      pointsPerQuestion: 2,
    });
  });

  it('asks for a value when the custom penalty is left empty', async () => {
    const spy = vi.spyOn(api, 'startGradeJob');
    const user = userEvent.setup();
    renderForm();

    await user.click(screen.getByRole('checkbox', { name: /award partial points/i }));
    await user.click(screen.getByRole('radio', { name: /custom/i }));
    await submitWithFiles(user);

    expect(screen.getByText(/enter a wrong-answer penalty between 0 and 1/i)).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalled();
  });
});

describe('Template generator exam title', () => {
  afterEach(() => vi.restoreAllMocks());

  const submit = async (title?: string) => {
    const user = userEvent.setup();
    if (title !== undefined) {
      const input = screen.getByLabelText(/test \/ subject name/i);
      await user.clear(input);
      await user.type(input, title);
    }
    await user.click(screen.getByRole('button', { name: /download template/i }));
  };

  beforeEach(() => {
    window.URL.createObjectURL = vi.fn(() => 'blob:x');
    window.URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    render(<TemplateGenerator />);
  });

  it('omits the title when empty and sends it trimmed otherwise', async () => {
    const spy = vi.spyOn(api, 'getTemplate').mockResolvedValue({ blob: new Blob(), unsupportedCharacters: [] });

    await submit('   ');
    expect(spy).toHaveBeenLastCalledWith(20, 4, undefined);

    await submit('  Matematică  ');
    expect(spy).toHaveBeenLastCalledWith(20, 4, 'Matematică');
  });

  it('limits the title to 60 characters and shows a counter', async () => {
    await submit('a'.repeat(70));
    expect(screen.getByLabelText(/test \/ subject name/i)).toHaveValue('a'.repeat(60));
    expect(screen.getByText('60/60')).toBeInTheDocument();
  });

  it('warns about characters the template font cannot render', async () => {
    vi.spyOn(api, 'getTemplate').mockResolvedValue({ blob: new Blob(), unsupportedCharacters: ['中'] });

    await submit('中');
    expect(await screen.findByText(/cannot render these characters.*中/i)).toBeInTheDocument();
  });
});
