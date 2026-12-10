import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Navigate } from "react-router-dom";
import { useResults } from "../results/ResultsContext";
import { readDebugImage, type CandidateResult, type QuestionResult, type ScoringPolicy } from "../results/resultsData";

type SortKey = "grade-desc" | "grade-asc" | "name";
type FilterKey = "all" | "incorrect" | "unanswered";

type QuestionStatus = "correct" | "partial" | "incorrect" | "unanswered" | "no-key";

const STATUS_LABEL: Record<QuestionStatus, string> = {
  correct: "Correct",
  partial: "Partially correct",
  incorrect: "Incorrect",
  unanswered: "Unanswered",
  "no-key": "No answer key",
};

const IMAGE_TYPES: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  bmp: "image/bmp",
  tif: "image/tiff",
  tiff: "image/tiff",
};

const formatPercent = (value: number) => `${Number.isInteger(value) ? value : value.toFixed(1)}%`;
const formatFill = (confidence: number) => `${Math.round(confidence * 100)}%`;
const formatPoints = (value: number) => `${Math.round(value * 100) / 100}`;

/** Points are only worth showing when they carry more information than the correct/total count. */
const usesCustomPoints = (scoring: ScoringPolicy | null) =>
  scoring !== null &&
  (scoring.mode === "partial" || scoring.pointsPerQuestion !== 1 || Object.keys(scoring.points).length > 0);

const questionStatus = (question: QuestionResult): QuestionStatus => {
  if (question.isCorrect === null) return "no-key";
  if (question.selected.length === 0) return "unanswered";
  if (question.isCorrect) return "correct";
  return (question.awardedPoints ?? 0) > 0 ? "partial" : "incorrect";
};

const countStatus = (candidate: CandidateResult, status: QuestionStatus) =>
  candidate.perQuestion.filter((question) => questionStatus(question) === status).length;

const matchesFilter = (candidate: CandidateResult, filter: FilterKey) => {
  if (filter === "incorrect") return countStatus(candidate, "incorrect") + countStatus(candidate, "partial") > 0;
  if (filter === "unanswered") return countStatus(candidate, "unanswered") > 0;
  return true;
};

const compareCandidates = (sort: SortKey) => (a: CandidateResult, b: CandidateResult) => {
  if (sort === "grade-desc") return b.grade - a.grade || a.candidate.localeCompare(b.candidate);
  if (sort === "grade-asc") return a.grade - b.grade || a.candidate.localeCompare(b.candidate);
  return a.candidate.localeCompare(b.candidate, undefined, { numeric: true });
};

const DebugImageDialog: React.FC<{ title: string; zipBytes: Uint8Array; path: string; onClose: () => void }> = ({
  title,
  zipBytes,
  path,
  onClose,
}) => {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const bytes = readDebugImage(zipBytes, path);
    if (!bytes) {
      setFailed(true);
      return;
    }
    const extension = path.split(".").pop()?.toLowerCase() ?? "";
    const objectUrl = URL.createObjectURL(new Blob([new Uint8Array(bytes)], { type: IMAGE_TYPES[extension] }));
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [zipBytes, path]);

  useEffect(() => {
    closeButton.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div className="results-modal-backdrop" onClick={onClose}>
      <div
        className="results-modal"
        role="dialog"
        aria-modal="true"
        aria-label={`Debug image for ${title}`}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="results-modal-header">
          <strong className="results-modal-title">{title}</strong>
          <button type="button" className="results-button" onClick={() => setZoomed((value) => !value)} disabled={!url}>
            {zoomed ? "Fit to screen" : "Zoom to full size"}
          </button>
          <button type="button" className="results-button" onClick={onClose} ref={closeButton}>
            Close
          </button>
        </div>
        <div className="results-modal-body">
          {failed && <p className="error">The debug image could not be loaded.</p>}
          {!failed && !url && <p role="status">Loading image...</p>}
          {url && <img className={zoomed ? "results-debug-image zoomed" : "results-debug-image"} src={url} alt={`Debug view of ${title}`} />}
        </div>
      </div>
    </div>
  );
};

const QuestionRow: React.FC<{ question: QuestionResult; showPoints: boolean }> = ({ question, showPoints }) => {
  const status = questionStatus(question);
  const letters = Object.keys(question.confidences).sort();

  return (
    <li className={`results-question status-${status}`}>
      <div className="results-question-head">
        <span className="results-question-number">Q{question.question}</span>
        <span className={`results-badge status-${status}`}>{STATUS_LABEL[status]}</span>
        {showPoints && question.awardedPoints !== null && question.maxPoints !== null && (
          <span className="results-question-points">
            {formatPoints(question.awardedPoints)} / {formatPoints(question.maxPoints)} pts
          </span>
        )}
        <span className="results-question-answers">
          Selected: {question.selected.length > 0 ? question.selected.join(", ") : "none"}
          {question.correctAnswers && <> · Correct: {question.correctAnswers.join(", ")}</>}
        </span>
      </div>
      <ul className="results-options" aria-label={`Fill percentage per option for question ${question.question}`}>
        {letters.map((letter) => {
          const selected = question.selected.includes(letter);
          const isKey = question.correctAnswers?.includes(letter) ?? false;
          const classes = ["results-option", selected ? "selected" : "", isKey ? "key" : ""].filter(Boolean).join(" ");
          return (
            <li key={letter} className={classes}>
              <span className="results-option-letter">{letter}</span>
              <span>{formatFill(question.confidences[letter])}</span>
              {selected && <span className="visually-hidden"> (selected)</span>}
              {isKey && <span className="visually-hidden"> (correct answer)</span>}
            </li>
          );
        })}
      </ul>
    </li>
  );
};

const CandidateCard: React.FC<{
  candidate: CandidateResult;
  showPoints: boolean;
  onShowDebug: (candidate: CandidateResult) => void;
}> = ({ candidate, showPoints, onShowDebug }) => {
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();
  const partialCount = countStatus(candidate, "partial");
  const hasPoints = showPoints && candidate.awardedPoints !== null && candidate.maxPoints !== null;

  return (
    <li className="results-candidate">
      <button
        type="button"
        className="results-candidate-header"
        aria-expanded={expanded}
        aria-controls={panelId}
        onClick={() => setExpanded((value) => !value)}
      >
        <span className="results-candidate-name">{candidate.candidate}</span>
        <span className="results-candidate-score">
          {formatPercent(candidate.grade)}
          <small>
            {" "}
            (
            {hasPoints
              ? `${formatPoints(candidate.awardedPoints ?? 0)}/${formatPoints(candidate.maxPoints ?? 0)} pts`
              : `${candidate.correctCount}/${candidate.totalQuestions}`}
            )
          </small>
        </span>
      </button>

      {expanded && (
        <div id={panelId} className="results-candidate-body">
          <div className="results-candidate-actions">
            <span>
              {countStatus(candidate, "correct")} correct ·{" "}
              {partialCount > 0 && <>{partialCount} partially correct · </>}
              {countStatus(candidate, "incorrect")} incorrect · {countStatus(candidate, "unanswered")} unanswered
            </span>
            {candidate.debugImage && (
              <button type="button" className="results-button" onClick={() => onShowDebug(candidate)}>
                View debug image
              </button>
            )}
          </div>
          <ul className="results-questions">
            {candidate.perQuestion.map((question) => (
              <QuestionRow key={question.question} question={question} showPoints={showPoints} />
            ))}
          </ul>
        </div>
      )}
    </li>
  );
};

export const ResultsPage: React.FC = () => {
  const { ready, results, persisted, clearResults } = useResults();
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortKey>("grade-desc");
  const [filter, setFilter] = useState<FilterKey>("all");
  const [debugCandidate, setDebugCandidate] = useState<CandidateResult | null>(null);
  const closeDebug = useCallback(() => setDebugCandidate(null), []);

  const candidates = results?.batch.candidates;
  const visible = useMemo(() => {
    const query = search.trim().toLowerCase();
    return (candidates ?? [])
      .filter((candidate) => candidate.candidate.toLowerCase().includes(query) && matchesFilter(candidate, filter))
      .sort(compareCandidates(sort));
  }, [candidates, search, sort, filter]);

  if (!ready) {
    return (
      <div className="card results-page" role="status">
        Loading results...
      </div>
    );
  }
  if (!results) {
    return <Navigate to="/" replace />;
  }

  const { batch, zipBytes } = results;
  const showPoints = usesCustomPoints(batch.scoring);
  const grades = batch.candidates.map((candidate) => candidate.grade);
  const average = grades.length ? grades.reduce((sum, grade) => sum + grade, 0) / grades.length : 0;

  return (
    <div className="card results-page">
      <div className="results-title-row">
        <h2>Results</h2>
        <button type="button" className="results-button danger" onClick={() => void clearResults()}>
          Clear results
        </button>
      </div>

      {!persisted && (
        <p className="warning" role="status">
          Your browser blocked local storage, so these results will be lost when you reload or close this tab. Keep the
          downloaded ZIP.
        </p>
      )}

      <dl className="results-summary" aria-label="Batch summary">
        <div>
          <dt>Candidates</dt>
          <dd>{batch.candidates.length}</dd>
        </div>
        <div>
          <dt>Average</dt>
          <dd>{formatPercent(Math.round(average * 10) / 10)}</dd>
        </div>
        <div>
          <dt>Lowest</dt>
          <dd>{grades.length ? formatPercent(Math.min(...grades)) : "–"}</dd>
        </div>
        <div>
          <dt>Highest</dt>
          <dd>{grades.length ? formatPercent(Math.max(...grades)) : "–"}</dd>
        </div>
        {batch.fillThreshold !== null && (
          <div>
            <dt>Fill threshold</dt>
            <dd>{batch.fillThreshold}</dd>
          </div>
        )}
        {batch.scoring?.mode === "partial" && (
          <>
            <div>
              <dt>Scoring</dt>
              <dd>Partial</dd>
            </div>
            <div>
              <dt>Wrong penalty</dt>
              <dd>{batch.scoring.wrongPenalty}</dd>
            </div>
          </>
        )}
      </dl>
      {batch.generatedAt && !Number.isNaN(Date.parse(batch.generatedAt)) && (
        <p className="results-generated">Graded {new Date(batch.generatedAt).toLocaleString()}</p>
      )}

      {batch.failedImages.length > 0 && (
        <div className="results-failed" role="alert">
          <strong>{batch.failedImages.length} image(s) could not be graded:</strong>
          <ul>
            {batch.failedImages.map((failed) => (
              <li key={failed.filename}>
                {failed.filename}: {failed.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="results-controls">
        <div className="input-group">
          <label htmlFor="results-search">Search candidate</label>
          <input id="results-search" type="text" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <div className="input-group">
          <label htmlFor="results-sort">Sort by</label>
          <select id="results-sort" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            <option value="grade-desc">Grade (high to low)</option>
            <option value="grade-asc">Grade (low to high)</option>
            <option value="name">Name</option>
          </select>
        </div>
        <div className="input-group">
          <label htmlFor="results-filter">Show</label>
          <select id="results-filter" value={filter} onChange={(e) => setFilter(e.target.value as FilterKey)}>
            <option value="all">All candidates</option>
            <option value="incorrect">With incorrect answers</option>
            <option value="unanswered">With unanswered questions</option>
          </select>
        </div>
      </div>

      <p className="results-count" role="status">
        Showing {visible.length} of {batch.candidates.length}
      </p>
      <ul className="results-candidates">
        {visible.map((candidate) => (
          <CandidateCard
            key={candidate.id}
            candidate={candidate}
            showPoints={showPoints}
            onShowDebug={setDebugCandidate}
          />
        ))}
      </ul>

      {debugCandidate?.debugImage && (
        <DebugImageDialog
          title={debugCandidate.candidate}
          zipBytes={zipBytes}
          path={debugCandidate.debugImage}
          onClose={closeDebug}
        />
      )}
    </div>
  );
};
