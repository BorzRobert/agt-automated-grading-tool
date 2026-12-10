import { unzipSync } from "fflate";

export const SUPPORTED_SCHEMA_VERSION = 1;
const MAX_RESULTS_JSON_BYTES = 100 * 1024 * 1024;
const DEBUG_DIRECTORY = "debug_results/";

export interface QuestionResult {
  question: number;
  selected: string[];
  isCorrect: boolean | null;
  /** Absent in batches created before partial points existed. */
  awardedPoints: number | null;
  maxPoints: number | null;
  correctAnswers: string[] | null;
  confidences: Record<string, number>;
}

export interface CandidateResult {
  /** Position in the batch; stable key because candidate names may repeat. */
  id: number;
  candidate: string;
  grade: number;
  correctCount: number;
  totalQuestions: number;
  awardedPoints: number | null;
  maxPoints: number | null;
  perQuestion: QuestionResult[];
  debugImage: string | null;
}

export interface FailedImage {
  filename: string;
  reason: string;
}

export interface ScoringPolicy {
  mode: "all_or_nothing" | "partial";
  wrongPenalty: number;
  pointsPerQuestion: number;
  points: Record<string, number>;
}

export interface BatchResults {
  schemaVersion: number;
  generatedAt: string | null;
  fillThreshold: number | null;
  scoring: ScoringPolicy | null;
  answerKey: Record<string, string[]>;
  candidates: CandidateResult[];
  failedImages: FailedImage[];
}

export class ResultsFormatError extends Error {}

type Json = Record<string, unknown>;

const fail = (what: string): never => {
  throw new ResultsFormatError(`The results file is not valid (${what}).`);
};

const asObject = (value: unknown, what: string): Json =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Json) : fail(what);

const asArray = (value: unknown, what: string): unknown[] => (Array.isArray(value) ? value : fail(what));

const asString = (value: unknown, what: string): string => (typeof value === "string" ? value : fail(what));

const asNumber = (value: unknown, what: string): number =>
  typeof value === "number" && Number.isFinite(value) ? value : fail(what);

const asLetters = (value: unknown, what: string): string[] =>
  asArray(value, what).map((letter) => asString(letter, what));

/** Entry names come from a file we do not control, so only plain files inside `debug_results/` are ever read. */
export const isSafeDebugPath = (path: string): boolean =>
  path.startsWith(DEBUG_DIRECTORY) &&
  path.length > DEBUG_DIRECTORY.length &&
  path.length < 1024 &&
  !path.includes("\\") &&
  !path.includes("\0") &&
  !path.split("/").some((part) => part === ".." || part === ".");

const optionalNumber = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;

const parseScoring = (value: unknown): ScoringPolicy | null => {
  if (value == null) return null;
  const item = asObject(value, "scoring");
  const points: Record<string, number> = {};
  for (const [question, amount] of Object.entries(asObject(item.points ?? {}, "scoring points"))) {
    points[question] = asNumber(amount, "scoring points");
  }
  return {
    mode: item.mode === "partial" ? "partial" : "all_or_nothing",
    wrongPenalty: optionalNumber(item.wrong_penalty) ?? 1,
    pointsPerQuestion: optionalNumber(item.points_per_question) ?? 1,
    points,
  };
};

const parseQuestion = (raw: unknown): QuestionResult => {
  const item = asObject(raw, "question");
  const confidences: Record<string, number> = {};
  for (const [letter, value] of Object.entries(asObject(item.confidences ?? {}, "confidences"))) {
    confidences[letter] = asNumber(value, "confidence");
  }
  return {
    question: asNumber(item.question, "question number"),
    selected: asLetters(item.selected ?? [], "selected answers"),
    isCorrect: typeof item.is_correct === "boolean" ? item.is_correct : null,
    awardedPoints: optionalNumber(item.awarded_points),
    maxPoints: optionalNumber(item.max_points),
    correctAnswers: item.correct_answers == null ? null : asLetters(item.correct_answers, "correct answers"),
    confidences,
  };
};

const parseCandidate = (raw: unknown, id: number): CandidateResult => {
  const item = asObject(raw, "candidate");
  const debugImage = typeof item.debug_image === "string" && isSafeDebugPath(item.debug_image) ? item.debug_image : null;
  return {
    id,
    candidate: asString(item.candidate, "candidate name"),
    grade: asNumber(item.grade, "grade"),
    correctCount: asNumber(item.correct_count, "correct count"),
    totalQuestions: asNumber(item.total_questions, "question count"),
    awardedPoints: optionalNumber(item.awarded_points),
    maxPoints: optionalNumber(item.max_points),
    perQuestion: asArray(item.per_question, "questions").map(parseQuestion),
    debugImage,
  };
};

export const parseBatchResults = (raw: unknown): BatchResults => {
  const root = asObject(raw, "root");
  const schemaVersion = asNumber(root.schema_version, "schema version");
  if (schemaVersion !== SUPPORTED_SCHEMA_VERSION) {
    throw new ResultsFormatError(
      "These results were created with a different version of the grading server and cannot be shown here. The downloaded ZIP is still complete.",
    );
  }

  const answerKey: Record<string, string[]> = {};
  for (const [question, letters] of Object.entries(asObject(root.answer_key ?? {}, "answer key"))) {
    answerKey[question] = asLetters(letters, "answer key");
  }

  return {
    schemaVersion,
    generatedAt: typeof root.generated_at === "string" ? root.generated_at : null,
    fillThreshold: typeof root.fill_threshold === "number" ? root.fill_threshold : null,
    scoring: parseScoring(root.scoring),
    answerKey,
    candidates: asArray(root.candidates, "candidates").map((candidate, index) => parseCandidate(candidate, index)),
    failedImages: asArray(root.failed_images ?? [], "failed images").map((entry) => {
      const item = asObject(entry, "failed image");
      return { filename: asString(item.filename, "file name"), reason: asString(item.reason, "reason") };
    }),
  };
};

export const readBatchResults = (zipBytes: Uint8Array): BatchResults => {
  let entries: Record<string, Uint8Array>;
  try {
    entries = unzipSync(zipBytes, {
      filter: (file) => file.name === "results.json" && file.originalSize <= MAX_RESULTS_JSON_BYTES,
    });
  } catch {
    throw new ResultsFormatError("The results archive could not be read.");
  }

  const jsonBytes = entries["results.json"];
  if (!jsonBytes) {
    throw new ResultsFormatError(
      "The grading server did not include results data (results.json), so the viewer is unavailable. The downloaded ZIP is still complete.",
    );
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(new TextDecoder().decode(jsonBytes));
  } catch {
    throw new ResultsFormatError("The results file is not valid JSON.");
  }
  return parseBatchResults(parsed);
};

/** Decompresses a single debug image on demand so that large batches are never fully unpacked in memory. */
export const readDebugImage = (zipBytes: Uint8Array, path: string): Uint8Array | null => {
  if (!isSafeDebugPath(path)) return null;
  try {
    const entries = unzipSync(zipBytes, { filter: (file) => file.name === path });
    return entries[path] ?? null;
  } catch {
    return null;
  }
};
