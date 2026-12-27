<div align="center">

# 📚✨ Comic Study — PDF to Comic App

**Turn a boring study PDF into an illustrated comic you actually remember.**

[![Next.js](https://img.shields.io/badge/Next.js-16.4-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Gemini](https://img.shields.io/badge/Google%20Gemini-google--genai-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

*Upload up to 20 pages of selectable PDF text. Comic Study extracts the core concepts with verified page citations, adapts explanations to your reading level, draws comic panels three at a time with characters and diagrams, and generates an exam-ready summary you can share via a read-only link.*

</div>

---

## ⚡ Why Comic Study?

Dense lecture slides and 20-page handouts are hard to revise. **Comic Study** transforms static study PDFs into an interactive, story-driven workspace:

- **🔍 Grounded Concept Extraction** — Uses PyMuPDF (`pymupdf`) to extract text page-by-page, then identifies key concepts backed by **exact quotes verified against the source page**.
- **🎚️ Three Adaptive Reading Levels** — Switch any time between:
  - `Explain like I'm 2` (`eli2`)
  - `I know a little bit` (`little`)
  - `I'm revising` (`revising`)
  Each level gets its own concepts, panels, and exam summary.
- **🎨 Lazy Comic Panel Generation** — Panels are generated in batches of **3 at a time**, pairing dialogue, captions, and optional structured diagrams with Open Peeps character poses (**Mira** & **Dev**), backgrounds (**classroom**, **lab**, **library**), and props (**book**, **bulb**, **flask**).
- **📝 Exam Summary & Key Takeaways** — Generates a focused revision summary with page-cited takeaways.
- **🔗 Read-Only Share Links** — Share a clean `/s/[token]` link to let friends read the comic and summary **without exposing your original PDF**.
- **✏️ Editable Workspace** — Add, edit, or refine concepts before generating panels.

---

## 🏗️ Architecture

The Next.js frontend acts as the single browser-facing origin and proxies `/api/*` and `/assets/*` directly to the FastAPI backend via `next.config.mjs` rewrites.

```mermaid
flowchart LR
    Browser["Browser (Next.js 16 + React 19)"]
    Proxy["Next.js Rewrites (/api/*, /assets/*)"]
    API["FastAPI Backend (uvicorn)"]
    PDF["PyMuPDF Text Extractor"]
    LLM["Google Gemini (google-genai) / Fake LLM"]
    DB["SQLite (comic.db)"]
    Assets["Open Peeps Static Assets"]

    Browser --> Proxy --> API
    API --> PDF
    API --> LLM
    API --> DB
    API --> Assets
```

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend** | Next.js 16 (`app/`), React 19, TypeScript | App Router UI, workspace, share pages, `/api` proxy rewrites |
| **Styling & UI** | Tailwind CSS v4, shadcn, Lucide Icons, SWR | Responsive comic panels, modals, data fetching |
| **Backend API** | FastAPI, Uvicorn, Pydantic | REST API, validation, error handling, CORS |
| **PDF Parsing** | PyMuPDF (`pymupdf`) | Page-by-page selectable text extraction & hashing |
| **AI / LLM** | `google-genai` (`gemini-3.8-flash` default) | Concept extraction, panel scripting, exam summaries (+ `fake` mode for tests) |
| **Database** | SQLite (`backend/data/comic.db`) | Documents, pages, comics, concepts, panels, summaries, shares |
| **Testing** | Pytest, HTTPX | Backend API, citation verification, PDF & LLM unit/integration tests |

---

## 📁 Project Structure

```text
pdf-to-comic-app-fixed/
├── app/                        # Next.js App Router pages
│   ├── page.tsx                # Landing & PDF upload page
│   ├── c/[comicId]/page.tsx    # Interactive comic workspace
│   └── s/[token]/page.tsx      # Read-only shared comic view
├── components/                 # React UI components
│   ├── workspace/              # Concept cards, level picker, panel grid, dialogs
│   ├── share/                  # Read-only shared comic renderer
│   ├── comic-panel.tsx         # Comic panel frame & layout
│   ├── panel-art.tsx           # Character/background/prop compositor
│   └── panel-diagram.tsx       # Structured diagram renderer
├── lib/                        # API client, types, levels, sample panel
├── backend/
│   ├── app/
│   │   ├── main.py             # FastAPI app, lifespan, static assets, routers
│   │   ├── config.py           # Environment-driven Settings
│   │   ├── db.py & schema.sql  # SQLite connection & schema
│   │   ├── routers/            # documents, comics, assets, shares
│   │   └── services/           # pdf_text, concepts, panels, citations, llm, summaries, shares
│   ├── scripts/                # Asset builder & sample PDF generators
│   ├── samples/                # Sample study PDFs for testing
│   └── tests/                  # Pytest suite (API, assets, citations, PDF, LLM)
├── next.config.mjs             # Security headers & BACKEND_URL rewrites
└── package.json                # pnpm scripts & dependencies
```

---

## 🚀 Quick Start (Local Development)

### Prerequisites
- **Node.js 20+** and **pnpm** (`pnpm@12.3.4`)
- **Python 3.11+**
- A **Google Gemini API key** from [Google AI Studio](https://aistudio.google.com/) (optional if using `LLM_PROVIDER=fake` for local testing)

### 1. Start the FastAPI Backend

```bash
cd backend
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` and add your Gemini API key:

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.8-flash
```

Run the backend server:

```bash
uvicorn app.main:app --reload --port 8000
```

> Health check: `http://127.0.0.1:8000/api/health` • Swagger docs: `http://127.0.0.1:8000/docs`

### 2. Start the Next.js Frontend

In a new terminal at the project root:

```bash
pnpm install
pnpm dev
```

Open **`http://localhost:3000`** in your browser.

---

## 🧪 Running Backend Tests

```bash
cd backend
pytest
```

---

## 🔌 Core API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service status & active LLM provider/model |
| `POST` | `/api/documents` | Upload a PDF (up to 20 pages / 25 MB) & extract text |
| `POST` | `/api/comics` | Create a comic workspace for a document |
| `GET` | `/api/comics/{comic_id}` | Fetch workspace state for a reading level |
| `POST` | `/api/comics/{comic_id}/concepts/generate` | Extract level-specific concepts with page citations |
| `POST` | `/api/comics/{comic_id}/concepts` | Add a custom concept |
| `PATCH` | `/concepts/{concept_id}` | Update an existing concept |
| `POST` | `/api/comics/{comic_id}/panels/next` | Generate the next batch of comic panels |
| `POST` | `/api/comics/{comic_id}/summary` | Generate an exam summary & takeaways |
| `POST` | `/api/comics/{comic_id}/shares` | Create a read-only share link |

---

## ☁️ Deployment Guide

Because **Comic Study** pairs a **Next.js** frontend with a **FastAPI + SQLite + PyMuPDF** backend, deploy the two services together:

1. **Deploy the Backend (`backend/`)** to **Render**, **Railway**, **Fly.io**, or **Google Cloud Run**:
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Environment variables:
     - `LLM_PROVIDER=gemini`
     - `GEMINI_API_KEY=...`
     - `GEMINI_MODEL=gemini-3.8-flash`
     - `ALLOWED_ORIGINS=https://your-frontend-domain.vercel.app`
     - `FRONTEND_BASE_URL=https://your-frontend-domain.vercel.app`
     - `DATA_DIR=/data` (attach a persistent disk/volume if you want SQLite data to persist across restarts)
2. **Deploy the Frontend (root)** to **Vercel**:
   - Set environment variable `BACKEND_URL=https://your-backend-url.onrender.com`
   - `next.config.mjs` automatically rewrites `/api/*` and `/assets/*` to `BACKEND_URL` so the browser never hits CORS issues.

---

<div align="center">

Built with ❤️ using Next.js, FastAPI, PyMuPDF, Open Peeps, and Google Gemini.

</div>
