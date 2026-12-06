# Usage

1. Start the backend server
2. Start the frontend development server
3. Open your browser to `http://localhost:5173`
4. Upload a scanned answer sheet image
5. Submit for grading
6. Download the detailed results with confidence scores (`grade_results.zip`: `Grades.xlsx`, `results.json` and `debug_results/`)
7. Open the **Results** tab (shown after a successful batch) to browse each candidate: correct answers, per-option fill percentages and the debug image. The latest batch is stored in the browser's IndexedDB so the tab also works in a new browser tab; use **Clear results** to remove it.

See [Development](development.md) for how to start the servers and [Configuration](configuration.md) for answer sheet templates.
