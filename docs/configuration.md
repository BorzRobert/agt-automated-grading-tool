# Configuration

Answer sheet templates and configurations are located in the [`templates/`](../templates) directory. Each template includes an `example_config.json` file that defines the answer sheet structure and correct answers.

## Scoring (optional)

By default a question is **all-or-nothing**: it earns its point only when the selected options exactly match the correct ones. Add an optional `scoring` object to the configuration file to award partial credit on multi-answer questions:

```json
{
  "correct_answers": {
    "1": ["A", "C"],
    "2": "B",
    "3": ["B", "D", "E"]
  },
  "scoring": {
    "mode": "partial",
    "wrong_penalty": 0.5,
    "points_per_question": 1,
    "points": { "3": 2 }
  }
}
```

| Field | Default | Meaning |
| --- | --- | --- |
| `mode` | `"all_or_nothing"` | `"all_or_nothing"` or `"partial"`. |
| `wrong_penalty` | `1.0` | Weight (0 to 1) of every wrongly selected option in `partial` mode. `1.0` is strict, `0.5` lenient, `0` ignores wrong extras. |
| `points_per_question` | `1` | Points of a question (greater than 0, at most 1000). |
| `points` | `{}` | Per-question overrides keyed by question number. |

In `partial` mode, for a question with correct set `C` and selected set `S`:
`fraction = clamp((|S ∩ C| − wrong_penalty × |S \ C|) / |C|, 0, 1)` and `awarded = round(points × fraction, 2)`.
Single-answer questions stay binary (full points or 0), and selecting nothing scores 0.

Notes:

- `is_correct` is `true` only for **full** credit and `null` when the question has no entry in `correct_answers`; `correct_count` counts the fully correct questions.
- The grade is derived from points: `score_percent = Σ awarded / Σ max points × 100`. Questions without an answer key score 0 but still count towards the maximum, as before.
- The upload form has an **Award partial points** checkbox. Ticking it reveals the wrong-answer penalty (Strict 1.0, Lenient 0.5, No penalty 0 or custom) and points per question, and sends them together with `mode: "partial"`; they win over the configuration file. Left unticked, nothing is sent and the configuration file decides (all-or-nothing when it has no `scoring`). The effective policy is stored as `scoring` in `results.json`.
- Unknown or out-of-range scoring values are rejected before grading starts with a message explaining what is wrong.
- `Grades.xlsx` has `Points` and `Max points` columns, and `results.json` contains `awarded_points`/`max_points` per candidate and per question.
