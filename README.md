# Valecta AI Auditor

Valecta AI is a Streamlit-based assistant that ingests ISO 27001 documentation, audits it with AI-powered LangChain pipelines, validates supporting evidence, and produces polished HTML/PDF/Excel reports. It is tailored for internal auditors who need to cross-check policy wording against Annex A controls, confirm implementation evidence, and summarize findings for stakeholders.

## Features

- **🌐 Multi-Language Support** – Full internationalization (i18n) via Lokalise integration. Supports English, Dutch, German, French, Spanish, and more with easy translation management.
- **📊 Project Dashboard** – Card-based dashboard to select, create, and manage multiple audit projects with status overview.
- **🔄 Multi-Step Wizard** – Guided workflow through Company Setup, Contributors, File Management, Analysis, and Results Download.
- **🏢 Company & Contributor Registry** – Manage multiple audited entities and contributors with persistent storage.
- **📁 S3-Based File Storage** – All documents stored securely in encrypted AWS S3 buckets per project with automatic caching.
- **📄 Document Extraction Pipeline** – Batch-ingest PDF/DOCX policies and evidence; OCR (Tesseract + GPT-4 Vision) captures image-based text.
- **🌍 Auto-Translation** – Automatically detects document language and translates non-English content to English before analysis.
- **⚡ Async Clause Analysis** – Splits ISO control list into balanced chunks and processes them in parallel via OpenRouter for faster turnaround.
- **🔄 Model Failover** – Automatic failover from primary LLM (OpenAI) to fallback (Gemini) via OpenRouter for reliability.
- **🔍 Evidence Correlation** – Links controls to concrete evidence snippets, scoring each control ✅/🟡/❌ with targeted recommendations.
- **📊 Rich Reporting** – Exports `analysis.xlsx`, `summary.html`, and branded `summary.pdf` with versioning support.
- **📈 Versioning System** – Semantic versioning (v0.0.0, v0.0.1, etc.) for analysis reports, stored per project in S3.
- **💾 Database Integration** – PostgreSQL/Aurora support for structured storage of projects, controls, policies, and evidence.
- **🔐 Google OAuth** – Domain-restricted access via Google Workspace authentication.
- **📊 Monitoring** – Sentry integration for application and LLM prompt error tracking.
- **⚡ Performance Caching** – S3-based caching for extracted markdown and translations to speed up re-analysis.

## Prerequisites

- Python 3.10+ (tested on macOS 14+; works on Linux/Windows with equivalent dependencies)
- Tesseract OCR installed and available on your PATH
  - macOS: `brew install tesseract`
  - Ubuntu: `sudo apt-get install tesseract-ocr`
  - Windows: install from <https://github.com/UB-Mannheim/tesseract/wiki>
- An OpenRouter API key (or OpenAI API key as fallback)
- Optional: PostgreSQL/Aurora database for structured data storage
- Optional: Lokalise account for translation management
- Optional system libs for WeasyPrint (macOS: `brew install cairo pango gdk-pixbuf libffi`)

## Project Structure

```
Valecta_AI/
├── app.py                   # Streamlit entrypoint with wizard UI
├── chains/                  # LangChain prompt definitions
│   ├── audit_chain.py       # Policy analysis prompts
│   ├── evidence_chain.py   # Evidence validation prompts
│   ├── improvement_chain.py # Recommendations prompts
│   └── summary_report_chain.py # Executive summary generation
├── utils/                   # Helper modules
│   ├── i18n.py             # Lokalise translation integration
│   ├── db_utils.py         # PostgreSQL/Aurora database utilities
│   ├── s3_utils.py         # AWS S3 file storage and caching
│   ├── translation.py     # Document language detection and translation
│   ├── llm_factory.py     # OpenRouter LLM client factory
│   ├── auth.py            # Google OAuth authentication
│   ├── monitoring.py      # Sentry observability
│   └── ...                # Other utilities (OCR, file IO, etc.)
├── extractors/              # PDF/DOCX -> markdown converters
├── src/                    # Configuration and core modules
│   └── config.py          # Centralized settings and paths
├── data/                    # Static assets, ISO control list, templates
├── tests/                  # Unit and integration tests
├── scripts/                # Database population scripts
├── outputs/                # Generated reports (Excel/HTML/PDF)
├── .translations/          # Cached translation files (gitignored)
├── requirements.txt
├── schema.sql              # PostgreSQL schema for Aurora
├── LOKALISE_SETUP.md       # Lokalise integration guide
├── DATABASE_SETUP.md       # Database setup instructions
├── VERSIONING.md           # Report versioning documentation
└── README.md
```

## Setup

### 1. Clone & Enter the Project

```bash
git clone <repo-url> && cd Valecta_AI
```

### 2. Create a Virtual Environment (Recommended)

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root with the following variables:

#### Required

```env
# OpenRouter/LLM Configuration
OPENROUTER_API_KEY=your-openrouter-key
# OR use OpenAI directly:
OPENAI_API_KEY=sk-...  # Fallback if OpenRouter not configured

# OpenRouter Model Selection
OPENROUTER_PRIMARY_MODEL=openai/gpt-4o-mini
OPENROUTER_FALLBACK_MODEL=google/gemini-pro-1.5
OPENROUTER_TRANSLATION_MODEL=google/gemini-pro-1.5-mini
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
```

#### AWS S3 Configuration (Required for file storage)

```env
AWS_ACCESS_KEY_ID=your-access-key
AWS_SECRET_ACCESS_KEY=your-secret
AWS_SESSION_TOKEN=optional-session-token  # For temporary credentials
AWS_REGION=us-east-1
S3_BUCKET=valecta-encrypted-uploads
```

#### Google OAuth (Optional but Recommended)

```env
GOOGLE_CLIENT_ID=your-google-oauth-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-google-client-secret
GOOGLE_REDIRECT_URI=https://your-app-hosting-url
ALLOWED_GOOGLE_DOMAINS=valecta.ai,partner.com
DISABLE_GOOGLE_LOGIN=false  # Set to "true" to bypass for testing
```

#### Sentry Monitoring (Optional)

```env
SENTRY_DSN=https://<key>@sentry.io/<project>
APP_ENV=production
APP_RELEASE=2025.11.20
SENTRY_TRACES_SAMPLE_RATE=0.2
```

#### Lokalise i18n (Optional)

```env
LOKALISE_API_TOKEN=your_api_token
LOKALISE_PROJECT_ID=your_project_id
LOKALISE_BASE_URL=https://api.lokalise.com/api2/projects
DEFAULT_LANGUAGE=en
SUPPORTED_LANGUAGES=en,nl,de,fr,es
```

#### PostgreSQL/Aurora Database (Optional)

```env
DB_HOST=your-aurora-cluster-endpoint
DB_PORT=5432
DB_NAME=valecta
DB_USER=postgres
DB_PASSWORD=your-password
DB_SSLMODE=require
DB_POOL_MIN=1
DB_POOL_MAX=10
```

#### Other Configuration

```env
APP_BASE_URL=https://your-deployment-url
APP_TITLE="Valecta AI Auditor"
MAX_UPLOAD_BYTES=20971520  # 20 MB default
UPLOAD_RETENTION_HOURS=168  # 7 days default
```

### 5. Verify Tesseract

```bash
tesseract --version
```

If Tesseract isn't on PATH (e.g., Windows), update `utils/ocr.py` to point to the executable.

### 6. Set Up Database (Optional)

See [DATABASE_SETUP.md](DATABASE_SETUP.md) for detailed instructions on:
- Creating an Aurora PostgreSQL cluster
- Running the schema SQL
- Populating ISO 27001 controls

### 7. Set Up Lokalise (Optional)

See [LOKALISE_SETUP.md](LOKALISE_SETUP.md) for detailed instructions on:
- Creating a Lokalise project
- Uploading translation keys
- Managing translations

## Running the App

```bash
streamlit run app.py
```

The UI opens in your browser (default: <http://localhost:8501>).

## Usage Flow

### 1. Authentication

- **Sign in with Google** – Only emails from `ALLOWED_GOOGLE_DOMAINS` can proceed (unless disabled for testing).

### 2. Project Dashboard

- **Select or Create Project** – Use the card-based dashboard to:
  - View existing projects with status indicators
  - Create a new project/company
  - Switch between projects

### 3. Audit Workflow (Multi-Step Wizard)

The wizard guides you through 5 steps:

#### Step 1: Company Setup
- Select or create the target company (primary audited entity)
- Add supporting companies if needed
- Manage company list

#### Step 2: Contributors
- Add contributors who will be involved in the audit
- Manage contributor list

#### Step 3: Manage Project Files
- Upload policy and evidence files (PDF or DOCX)
- Files are automatically uploaded to S3 under the project directory
- Select/deselect files for analysis
- Delete files you no longer need
- Files are cached for faster re-analysis

#### Step 4: Run Analysis
- Review selected files
- Click **"🚀 Start Analysis"** (or **"🔄 Reevaluate"** if results exist)
- The app will:
  - Extract text + OCR from each document
  - Automatically detect language and translate non-English content to English
  - Run parallel ISO clause batches via OpenRouter (with automatic failover)
  - Cross-check evidence and merge results into `analysis.xlsx`
  - Generate branded HTML + PDF executive summaries
  - Store reports in S3 with semantic versioning (v0.0.0, v0.0.1, etc.)

#### Step 5: Download Results
- View and download reports from any version
- Download `analysis.xlsx`, `summary.html`, or `summary.pdf`
- Access historical versions of analysis reports

### 4. Project Files View

- Browse all files stored in S3 for a project
- Download files via presigned URLs
- Delete files when no longer needed

## Configuration Tips

### ISO Controls

- Update `data/ISO_27001_2022_Controls_List.json` to customize the clause set
- `utils/file_utils.get_controls()` splits the DataFrame into five near-equal batches
- Adjust the batching strategy if needed

### Report Template

- Replace `data/ISO 27001 - Valecta - Template - Report.docx` to change branding or wording

### Model Selection

- Configure `OPENROUTER_PRIMARY_MODEL` and `OPENROUTER_FALLBACK_MODEL` for automatic failover
- Use OpenRouter dashboard for token analytics
- Adjust models in `.env` without code changes

### OCR Configuration

- `utils/ocr.extract_text_from_image()` uses both Tesseract and GPT-4 Vision
- Disable the LLM portion if cost or latency is a concern

### Upload Guardrails

- Override `MAX_UPLOAD_BYTES` (default 20 MB) in `.env`
- Files are validated by MIME type and size before upload

### Google Login

- Supply `GOOGLE_*` variables plus comma-separated `ALLOWED_GOOGLE_DOMAINS`
- Set `DISABLE_GOOGLE_LOGIN=true` for local testing
- Requests from other domains are blocked before any data loads

### Sentry Monitoring

- Set `SENTRY_DSN` to capture application and LLM prompt errors
- Configure `APP_ENV` and `APP_RELEASE` for better error tracking
- Adjust `SENTRY_TRACES_SAMPLE_RATE` for performance monitoring

### S3 Storage

- All policy/evidence files stored per project in encrypted S3 bucket
- Automatic caching of extracted markdown and translations
- Use **Project Files** view to browse/download/delete files
- Files organized by project: `{project}/policies/` and `{project}/evidence/`
- Reports stored with versioning: `{project}/reports/v{version}/`

### Auto-Translation

- Set `OPENROUTER_TRANSLATION_MODEL` (defaults to lightweight Gemini variant)
- All documents automatically translated to English before analysis
- Translations cached in S3 for performance
- See [LOKALISE_SETUP.md](LOKALISE_SETUP.md) for UI translation setup

### Database Integration

- Configure PostgreSQL/Aurora connection for structured data storage
- Store projects, controls, policies, and evidence in database
- View database connection status in the app sidebar
- See [DATABASE_SETUP.md](DATABASE_SETUP.md) for setup instructions

### Versioning

- Analysis reports use semantic versioning (v0.0.0, v0.0.1, etc.)
- Each version stored separately in S3
- Access historical reports via version selector
- See [VERSIONING.md](VERSIONING.md) for details

### Internationalization

- Configure Lokalise for UI translations
- Support multiple languages (English, Dutch, German, French, Spanish, etc.)
- Language selector in sidebar
- See [LOKALISE_SETUP.md](LOKALISE_SETUP.md) for setup

## Troubleshooting

### Selectbox Errors on First Run

- Seed `data/companies.json` with at least one company entry, or
- Add a company via the UI before interacting with selectors

### Missing Evidence Column

- Ensure evidence files are uploaded
- Otherwise `merged_df` may lack the `Evidence` column

### WeasyPrint Failures

- Confirm `cairo`, `pango`, and `gdk-pixbuf` are installed
- On macOS: `brew install cairo pango gdk-pixbuf libffi`
- Reinstall via Homebrew if PDF generation fails

### Tesseract Not Found

- Confirm the binary path
- Update `utils/ocr.configure_tesseract_path()` if needed

### Upload Rejected

- PDFs/DOCX files over the configured size limit are blocked
- Check file metadata or adjust `MAX_UPLOAD_BYTES`
- Verify MIME type is allowed

### S3 Access Errors

- Check AWS credentials in `.env`
- Verify S3 bucket exists and is accessible
- Check IAM permissions for read/write access
- Errors are automatically sent to Sentry if configured

### Database Connection Issues

- Verify database credentials in `.env`
- Check network connectivity to Aurora cluster
- Ensure database exists and schema is applied
- Connection status shown in app sidebar

### Translation Issues

- Verify Lokalise API token and project ID
- Check that translations are published in Lokalise
- Clear translation cache: delete `.translations/` directory
- See [LOKALISE_SETUP.md](LOKALISE_SETUP.md) for troubleshooting

## Tests

Install dev dependencies (already covered in `requirements.txt`) and run:

```bash
pytest
```

The tests cover:
- Security (filename sanitization)
- File utilities (S3 integration, caching)
- Translation utilities
- Database connectivity
- S3 access and error handling
- LLM factory configuration
- Sentry monitoring

Run specific test files:

```bash
pytest tests/test_security.py
pytest tests/test_s3_access.py
pytest tests/test_translation.py
pytest tests/test_db_connection.py
```

## Additional Documentation

- **[LOKALISE_SETUP.md](LOKALISE_SETUP.md)** – Complete guide for setting up Lokalise i18n integration
- **[DATABASE_SETUP.md](DATABASE_SETUP.md)** – Instructions for PostgreSQL/Aurora database setup
- **[VERSIONING.md](VERSIONING.md)** – Documentation on report versioning system
- **[services_diagram.md](services_diagram.md)** – Architecture diagram of integrated services

## Roadmap Ideas

- [ ] In-app management of generated reports (preview/share links)
- [ ] Background task queue for long-running OCR + LLM calls
- [ ] Automated regression tests for parsing + report generation
- [ ] Real-time collaboration features
- [ ] Advanced analytics dashboard
- [ ] Integration with compliance frameworks beyond ISO 27001

## License

Specify your chosen license here (e.g., MIT). If none applies yet, note "All rights reserved" until finalized.
