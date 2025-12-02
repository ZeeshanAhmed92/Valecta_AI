```mermaid
flowchart TD
    subgraph Client
        UI["Streamlit Web App<br/>(Wizard + Dashboard + Dev Tools)"]
        Timer["Progress Tracker + JS Console"]
    end
    UI --> Timer

    %% Identity & Localization
    UI -->|OAuth 2.0| Google["Google Identity Platform"]
    UI -->|i18n Sync| Lokalise["Lokalise API<br/>(translations cache)"]

    %% Data Persistence
    UI -->|CRUD + Analytics| Aurora["Amazon Aurora PostgreSQL<br/>(companies, projects, controls, evidence)"]
    UI -->|Upload / Download| S3["AWS S3 (encrypted)<br/>project files · report versions · caches"]
    S3 -->|Policy/Evidence + cached markdown| UI

    %% LLM & Translation
    UI -->|LLM / Translation API| OpenRouter["OpenRouter.ai Gateway<br/>(parallel batching + throttling)"]
    OpenRouter -->|Primary| OpenAI["OpenAI GPT-4/GPT-4o"]
    OpenRouter -->|Fallback| Gemini["Google Gemini 1.5"]

    %% Processing pipeline
    subgraph Processing
        Extract["PyMuPDF · python-docx<br/>Markdown extraction"]
        OCR["Tesseract + GPT-4 Vision OCR"]
        Translate["Language detection + conditional translation"]
        Batch["Parallel clause batching<br/>(configurable batch size)"]
    end
    UI --> Extract
    Extract --> OCR
    Extract --> Translate
    Translate --> Batch
    Batch --> OpenRouter
    OpenRouter --> UI

    %% Report Generation
    subgraph Reports
        Summary["Control Summary Generator<br/>(compliance stats per version)"]
        Excel["Excel Reports"]
        PDF["PDF Reports"]
        HTML["HTML Reports"]
    end
    UI --> Summary
    Summary --> Excel
    Summary --> PDF
    Summary --> HTML
    Excel --> S3
    PDF --> S3
    HTML --> S3

    %% Monitoring & Observability
    UI -->|App + Prompt errors| Sentry["Sentry Cloud<br/>(explicit integrations only)"]
    S3 -.->|Download failures| Sentry
    Aurora -.->|Connection health| Sentry
    Sentry -->|Alerts & Dashboards| Team["Valecta Engineering"]
```

**Service Roles**

- **Google Identity Platform** – Enforces Google Workspace SSO with verified domains before the app renders.
- **Lokalise API** – Central source of truth for UI copy; Streamlit pulls and caches translations per locale.
- **Amazon Aurora PostgreSQL** – Stores companies, projects, annex controls, project controls, evidence, policies, and analysis version metadata (with tests + health indicator). Cascading deletes ensure data consistency.
- **AWS S3** – Only file store: uploads, OCR/translation caches, and versioned report outputs (Excel, PDF, HTML, control summaries). Also feeds deletion workflow.
- **OpenRouter.ai** – Single gateway for all LLM traffic (analysis + translation) with automatic failover between OpenAI and Gemini families. Supports parallel batching with configurable batch size and concurrency limits.
- **PyMuPDF / python-docx / Tesseract + GPT-4 Vision** – Extraction & OCR stack used before LLM analysis; results cached per file hash in S3.
- **Parallel Processing** – ISO 27001 controls are batched (default 10 per batch) and processed concurrently (default 4 parallel tasks) for faster analysis turnaround.
- **Control Summary** – Generates compliance statistics (fully compliant, partially implemented, not implemented) with detailed control listings per analysis version.
- **Sentry** – Observability for Streamlit runtime, prompt errors, and infrastructure issues. Uses explicit integrations (Logging, Stdlib) to avoid auto-detection conflicts.

