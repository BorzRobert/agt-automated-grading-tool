# Installation

## Prerequisites
- Python 3.11 or higher
- Node.js 22 (22.22.2 or newer) or higher
- npm

## Backend Setup

```bash
cd server
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt  # runtime + test dependencies (use requirements.txt for runtime only)
```

## Frontend Setup

```bash
cd frontend
npm install
```

Next: [Development](development.md)
