import React, { useEffect, useRef, useState } from "react";

interface DropZoneProps {
  id: string;
  label: string;
  hint: string;
  /** Same syntax as the `accept` attribute: mime types, `type/*` wildcards or `.ext` entries. */
  accept: string;
  multiple?: boolean;
  files: File[];
  onChange: (files: File[]) => void;
  showThumbnails?: boolean;
}

const fileKey = (file: File) => `${file.name}|${file.size}|${file.lastModified}`;

const isAccepted = (file: File, accept: string) =>
  accept
    .split(",")
    .map((token) => token.trim().toLowerCase())
    .filter(Boolean)
    .some((token) => {
      if (token.startsWith(".")) return file.name.toLowerCase().endsWith(token);
      if (token.endsWith("/*")) return file.type.toLowerCase().startsWith(token.slice(0, -1));
      return file.type.toLowerCase() === token;
    });

const formatFileSize = (bytes: number) => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

const Thumbnail: React.FC<{ file: File }> = ({ file }) => {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    if (typeof URL.createObjectURL !== "function") return;
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);

  return url ? <img className="dropzone-thumb" src={url} alt="" /> : <span className="dropzone-thumb" aria-hidden="true" />;
};

export const DropZone: React.FC<DropZoneProps> = ({
  id,
  label,
  hint,
  accept,
  multiple = false,
  files,
  onChange,
  showThumbnails = false,
}) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [isError, setIsError] = useState(false);

  const report = (text: string | null, error = false) => {
    setMessage(text);
    setIsError(error);
  };

  const handleIncoming = (incoming: File[]) => {
    if (incoming.length === 0) return;

    const valid = incoming.filter((file) => isAccepted(file, accept));
    const rejected = incoming.filter((file) => !isAccepted(file, accept));
    const rejectedText =
      rejected.length > 0 ? `Not accepted (wrong file type): ${rejected.map((file) => file.name).join(", ")}.` : "";

    if (valid.length === 0) {
      report(rejectedText, true);
      return;
    }

    if (!multiple) {
      const extraText = valid.length > 1 ? `Only one file is allowed; using "${valid[0].name}".` : "";
      onChange([valid[0]]);
      const text = [rejectedText, extraText].filter(Boolean).join(" ");
      report(text || null, text !== "");
      return;
    }

    const known = new Set(files.map(fileKey));
    const added: File[] = [];
    let duplicates = 0;
    for (const file of valid) {
      const key = fileKey(file);
      if (known.has(key)) {
        duplicates += 1;
        continue;
      }
      known.add(key);
      added.push(file);
    }
    if (added.length > 0) onChange([...files, ...added]);

    const notes = [
      rejectedText,
      duplicates > 0 ? `${duplicates} duplicate file(s) were ignored.` : "",
    ].filter(Boolean);
    report(notes.join(" ") || null, rejected.length > 0);
  };

  const removeFile = (index: number) => {
    onChange(files.filter((_, i) => i !== index));
    report(null);
  };

  const clearAll = () => {
    onChange([]);
    report(null);
  };

  const openPicker = () => inputRef.current?.click();

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      openPicker();
    }
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    handleIncoming(Array.from(e.dataTransfer.files));
  };

  const classes = ["dropzone"];
  if (dragging) classes.push("dropzone--dragging");
  if (files.length > 0) classes.push("dropzone--populated");
  if (isError) classes.push("dropzone--error");

  const labelId = `${id}-label`;
  const hintId = `${id}-hint`;
  const messageId = `${id}-message`;

  return (
    <div className="input-group dropzone-group">
      <span id={labelId} className="dropzone-label">
        {label}
      </span>

      <div
        className={classes.join(" ")}
        role="button"
        tabIndex={0}
        aria-labelledby={labelId}
        aria-describedby={`${hintId} ${messageId}`}
        onClick={openPicker}
        onKeyDown={handleKeyDown}
        onDragEnter={handleDragOver}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <span className="dropzone-icon" aria-hidden="true">
          ⬆
        </span>
        <span className="dropzone-text">
          {dragging ? "Drop to add" : "Drag & drop here, or tap to browse"}
        </span>
        <span id={hintId} className="dropzone-hint">
          {hint}
        </span>
      </div>
      <input
        ref={inputRef}
        id={id}
        data-testid={`${id}-input`}
        className="dropzone-input"
        type="file"
        accept={accept}
        multiple={multiple}
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          handleIncoming(Array.from(e.target.files ?? []));
          e.target.value = "";
        }}
      />

      <div id={messageId} className={isError ? "dropzone-message error" : "dropzone-message"} aria-live="polite">
        {message}
      </div>

      {files.length > 0 && (
        <div className="dropzone-files">
          <div className="dropzone-files-header">
            <span aria-live="polite">
              {files.length} {files.length === 1 ? "file" : "files"} selected
            </span>
            {multiple && (
              <button type="button" className="dropzone-clear" onClick={clearAll}>
                Clear all
              </button>
            )}
          </div>
          <ul>
            {files.map((file, index) => (
              <li key={fileKey(file)} className="dropzone-file">
                {showThumbnails && <Thumbnail file={file} />}
                <span className="dropzone-file-name">{file.name}</span>
                <span className="dropzone-file-size">{formatFileSize(file.size)}</span>
                <button
                  type="button"
                  className="dropzone-remove"
                  aria-label={`Remove ${file.name}`}
                  onClick={() => removeFile(index)}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
