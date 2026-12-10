import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  extractErrorMessage,
  getGradeJobProgress,
  getGradeJobResult,
  startGradeJob,
  type ScoringOptions,
} from "../api";
import { useResults } from "../results/ResultsContext";
import { DropZone } from "./DropZone";

const POLL_INTERVAL_MS = 1000;

const downloadFile = (fileBlob: Blob) =>{
      const url = window.URL.createObjectURL(fileBlob);
      const downloadLink = document.createElement("a");
      downloadLink.href = url;
      downloadLink.download = "grade_results.zip";
      downloadLink.click();
      window.URL.revokeObjectURL(url);
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const PENALTY_PRESETS = [
  { value: "1", label: "Strict (1.0)", description: "Each wrong option cancels out one correct option." },
  { value: "0.5", label: "Lenient (0.5)", description: "Each wrong option removes half a correct option." },
  { value: "0", label: "No penalty (0)", description: "Wrong options are ignored." },
];

/** Turns the scoring controls into the values to send; returns an error message for invalid input.
 * With partial points off nothing is sent, so the configuration file stays in charge. */
const buildScoringOptions = (
  partialPoints: boolean,
  penaltyChoice: string,
  customPenalty: string,
  points: string,
): ScoringOptions | string => {
  if (!partialPoints) return {};

  if (penaltyChoice === "custom" && customPenalty.trim() === "") {
    return "Enter a wrong-answer penalty between 0 and 1.";
  }
  const penalty = Number(penaltyChoice === "custom" ? customPenalty : penaltyChoice);
  if (!Number.isFinite(penalty) || penalty < 0 || penalty > 1) {
    return "The wrong-answer penalty must be between 0 and 1.";
  }

  const value = Number(points);
  if (points.trim() === "" || !Number.isFinite(value) || value <= 0 || value > 1000) {
    return "Points per question must be greater than 0 and at most 1000.";
  }
  return { mode: "partial", wrongPenalty: penalty, pointsPerQuestion: value };
};

export const UploadForm: React.FC = () => {
  const [listOfImages, setListOfImages] = useState<File[]>([]);
  const [config, setConfig] = useState<File | null>(null);
  const [fillThreshold, setFillThreshold] = useState(0.5);
  const [partialPoints, setPartialPoints] = useState(false);
  const [penaltyChoice, setPenaltyChoice] = useState("1");
  const [customPenalty, setCustomPenalty] = useState("");
  const [pointsPerQuestion, setPointsPerQuestion] = useState("1");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ processed: number; total: number } | null>(null);
  const [viewerReady, setViewerReady] = useState(false);
  const [viewerNote, setViewerNote] = useState<string | null>(null);
  const { setResultsFromZip } = useResults();

  const ready = listOfImages.length > 0 && config !== null;
  let readinessHint: string;
  if (ready) {
    readinessHint = `Ready to grade ${listOfImages.length} ${listOfImages.length === 1 ? "image" : "images"} with ${config.name}.`;
  } else if (listOfImages.length === 0 && !config) {
    readinessHint = "Add exam images and a configuration file to continue.";
  } else if (listOfImages.length === 0) {
    readinessHint = "Add at least one exam image to continue.";
  } else {
    readinessHint = "Add a configuration (.json) file to continue.";
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setViewerReady(false);
    setViewerNote(null);

    if (listOfImages.length === 0 || !config) {
      setError("Please upload both the exam images and the configuration JSON.");
      return;
    }
    if (fillThreshold < 0 || fillThreshold > 1) {
      setError("Fill threshold must be between 0 and 1.");
      return;
    }
    const scoring = buildScoringOptions(partialPoints, penaltyChoice, customPenalty, pointsPerQuestion);
    if (typeof scoring === "string") {
      setError(scoring);
      return;
    }

    setLoading(true);
    setProgress({ processed: 0, total: listOfImages.length });

    try {
      const jobId = await startGradeJob(listOfImages, config, fillThreshold, scoring);

      let job = await getGradeJobProgress(jobId);
      setProgress({ processed: job.processed, total: job.total });
      while (job.status === "pending" || job.status === "running") {
        await sleep(POLL_INTERVAL_MS);
        job = await getGradeJobProgress(jobId);
        setProgress({ processed: job.processed, total: job.total });
      }

      if (job.status === "error") {
        setError(job.error ?? "Grading failed. Please check your images and configuration and try again.");
        return;
      }

      const resultBlob = await getGradeJobResult(jobId);
      downloadFile(resultBlob);

      try {
        await setResultsFromZip(resultBlob);
        setViewerReady(true);
      } catch (viewerError) {
        setViewerNote(
          viewerError instanceof Error
            ? viewerError.message
            : "The results viewer could not open this batch. The downloaded ZIP is still complete.",
        );
      }

      if (job.failed_images.length > 0) {
        setError(
          `${job.failed_images.length} of ${job.total} image(s) could not be graded and were skipped: ${job.failed_images.join(", ")}`,
        );
      }
    } catch (err) {
      setError(await extractErrorMessage(err));
    } finally {
      setLoading(false);
      setProgress(null);
    }
  };

  return (
    <div className="upload-form">
      <form onSubmit={handleSubmit}>
        <DropZone
          id="exam-images"
          label="Exam Images (.jpg, .png)"
          hint="Images only. You can add more files at any time."
          accept="image/*"
          multiple
          showThumbnails
          files={listOfImages}
          onChange={setListOfImages}
        />

        <DropZone
          id="config-file"
          label="Configuration (.json)"
          hint="One JSON file. Choosing or dropping another replaces it."
          accept="application/json,.json"
          files={config ? [config] : []}
          onChange={(files) => setConfig(files[0] ?? null)}
        />

        <div className="input-group">
          <label htmlFor="fill-threshold">Fill threshold</label>
          <input
            id="fill-threshold"
            type="number"
            min="0"
            max="1"
            step="0.05"
            value={fillThreshold}
            onChange={(e) => setFillThreshold(Number(e.target.value))}
          />
        </div>

        <div className={partialPoints ? "scoring-card open" : "scoring-card"}>
          <label className="scoring-toggle" htmlFor="partial-points">
            <input
              id="partial-points"
              type="checkbox"
              checked={partialPoints}
              onChange={(e) => setPartialPoints(e.target.checked)}
              aria-controls="partial-points-options"
              aria-describedby="partial-points-hint"
            />
            <span className="scoring-toggle-text">
              <span className="scoring-toggle-title">Award partial points</span>
              <span id="partial-points-hint" className="scoring-toggle-hint">
                {partialPoints
                  ? "Candidates earn part of a question's points when they mark some, but not all, of its correct answers."
                  : "A question counts only when all its correct answers (and no others) are marked, unless the configuration file says otherwise."}
              </span>
            </span>
          </label>

          {partialPoints && (
            <div id="partial-points-options" className="scoring-options">
              <fieldset className="scoring-penalty">
                <legend>Penalty for wrong options</legend>
                {PENALTY_PRESETS.map((preset) => (
                  <label key={preset.value} className="scoring-choice">
                    <input
                      type="radio"
                      name="wrong-penalty"
                      value={preset.value}
                      checked={penaltyChoice === preset.value}
                      onChange={() => setPenaltyChoice(preset.value)}
                    />
                    <span>
                      <strong>{preset.label}</strong>
                      <small>{preset.description}</small>
                    </span>
                  </label>
                ))}
                <label className="scoring-choice">
                  <input
                    type="radio"
                    name="wrong-penalty"
                    value="custom"
                    checked={penaltyChoice === "custom"}
                    onChange={() => setPenaltyChoice("custom")}
                  />
                  <span>
                    <strong>Custom</strong>
                    <small>A value between 0 and 1.</small>
                  </span>
                </label>
                {penaltyChoice === "custom" && (
                  <input
                    id="custom-penalty"
                    aria-label="Custom penalty"
                    type="number"
                    min="0"
                    max="1"
                    step="0.05"
                    placeholder="0.25"
                    value={customPenalty}
                    onChange={(e) => setCustomPenalty(e.target.value)}
                  />
                )}
              </fieldset>

              <div className="input-group">
                <label htmlFor="points-per-question">Points per question</label>
                <input
                  id="points-per-question"
                  type="number"
                  min="0"
                  step="any"
                  value={pointsPerQuestion}
                  onChange={(e) => setPointsPerQuestion(e.target.value)}
                />
                <small className="scoring-note">
                  Single-answer questions are always all-or-nothing. To give a specific question more points, use
                  <code> points </code> in the configuration file.
                </small>
              </div>
            </div>
          )}
        </div>

        <div className="action-bar">
          {(loading || error || viewerNote || viewerReady) && (
            <div className="action-messages">
              {loading && (
                <div className="progress-indicator" role="status" aria-live="polite">
                  <span className="spinner" aria-hidden="true" />
                  <span>
                    {progress && progress.total > 0
                      ? `Processing images... (${progress.processed} of ${progress.total})`
                      : "Starting up..."}
                  </span>
                </div>
              )}
              {error && <p className="error">{error}</p>}
              {viewerNote && <p className="warning">{viewerNote}</p>}
              {viewerReady && (
                <p className="success" role="status">
                  Grading finished and the ZIP was downloaded. <Link to="/results">View the results</Link>
                </p>
              )}
            </div>
          )}

          {!loading && (
            <p id="grade-hint" className={ready ? "action-hint ready" : "action-hint"}>
              {readinessHint}
            </p>
          )}

          <button type="submit" disabled={loading || !ready} aria-describedby="grade-hint">
            {loading ? "Grading..." : "Grade Exam"}
          </button>
        </div>
      </form>
    </div>
  );
};
