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
    expect(screen.getByRole('heading', { name: /automated grading tool/i })).toBeInTheDocument();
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
    expect(screen.queryByRole('heading', { name: /automated grading tool/i })).not.toBeInTheDocument();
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

  it('still asks for both inputs on submit', async () => {
    const user = userEvent.setup();
    renderForm();

    await user.click(screen.getByRole('button', { name: /grade exam/i }));
    expect(screen.getByText(/upload both the exam images and the configuration json/i)).toBeInTheDocument();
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
