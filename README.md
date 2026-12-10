# CSV AI Cleaner

CSV AI Cleaner is a local-first web application for inspecting, cleaning, validating, and analyzing CSV data. It combines a visual data-cleaning workflow with optional AI assistance. Users can review and edit a cleaning plan, preview the changes, and apply them without overwriting the original upload.

## Features

- Upload CSV, TSV, and text-delimited files.
- Profile data, inspect columns and data types, and identify missing values, duplicates, and possible type conversions.
- Review data quality findings and suggested cleaning steps before applying changes.
- Ask AI to create or edit a cleaning plan using natural-language instructions.
- Edit, version, restore, preview, and apply cleaning plans.
- Clean headers, whitespace, null placeholders, escaped text, duplicate columns, and other common CSV issues.
- Cast columns to integer, float, date, boolean, text, or pandas `object` dtype.
- Fill missing values, replace values, sort rows, and validate rows against rules.
- Save rejected rows separately so they can be reviewed and downloaded.
- Add derived columns for text statistics, sentiment, keywords, item counts, split fields, date parts, numeric bins, mapped values, and calculations.
- Inspect values and data types before and after the current cleaning plan.
- View quality scores and a step-by-step cleaning change log.
- Build DuckDB Gold analytics and run grouped counts, distinct counts, sums, and averages.
- Track cleaning runs, plan versions, and Delta table versions.

AI assistance is optional. When configured, AI can propose or edit the cleaning plan. Applying the plan is a separate user action.

## How to use the application

1. Start the frontend and backend.
2. Upload a CSV, TSV, or supported text-delimited file.
3. Review the data profile, findings, and cleaning plan.
4. Edit the plan manually or ask AI for a specific change.
5. Preview the plan and inspect the resulting data and dtypes.
6. Apply the plan to create cleaned data.
7. Download the cleaned file or any rejected rows.
8. Optionally build or refresh Gold analytics and run an aggregation.

A chat request changes the cleaning plan; it does not by itself regenerate the cleaned file. Review and apply the plan to produce the result.

Example requests:

- “Trim extra spaces in the city column.”
- “Convert the amount column to a number.”
- “Parse this date column as day/month/year.”
- “Make the city column pandas object dtype.”
- “Add a word count for the citation column.”
- “Keep duplicate rows; I have not confirmed they are invalid.”

Always review the proposed plan and preview before applying it.

## Architecture overview

```text
┌──────────────────────────────────────────────────────────┐
│ Angular frontend                                         │
│ Upload · Findings · Plan editor · Ask AI · Data inspector│
│ Preview · Change log · Downloads · Gold analytics        │
└───────────────────────────┬──────────────────────────────┘
                            │ HTTP / JSON
                            ▼
┌──────────────────────────────────────────────────────────┐
│ FastAPI backend                                          │
│ API controllers → services → cleaning engine/repositories│
└──────────────┬───────────────────────────┬───────────────┘
               │                           │
               ▼                           ▼
       Pandas cleaning engine       Optional Groq AI
       and cleaning steps           plan/chat requests
               │
               ├── Local CSV files
               ├── Spark + Delta Bronze/Silver tables
               ├── SQLite metadata and run history
               └── DuckDB Gold analytics
```

### Frontend

The Angular application provides the user-facing workspace. It communicates with the backend through REST APIs and includes views for uploading data, reviewing findings, editing plans, previewing data, inspecting dtypes, viewing run results, and using Gold analytics.

### Backend architecture

The backend is organized into API, service, engine, and repository layers:

```text
Angular frontend
       │
       │ HTTP requests
       ▼
FastAPI controllers
       │
       ▼
Application services
  ├── Dataset profiling, findings, and quality assessment
  ├── AI planning and chat
  ├── Cleaning plan validation and versioning
  ├── Preview, apply, and run coordination
  └── Gold analytics
       │
       ▼
Engines and repositories
  ├── Pandas engine and registered cleaning steps
  ├── File repository for source, cleaned, and rejected CSVs
  ├── Spark/Delta repository for Bronze and Silver tables
  ├── DuckDB repository for Gold analytics
  └── SQLite repository for metadata and history
```

- **Controllers** define HTTP endpoints and delegate work to services.
- **Pydantic schemas** validate API request and response data.
- **Services** coordinate application workflows and enforce application rules.
- **The Pandas engine** executes the registered cleaning steps and produces previews, change logs, and rejected rows.
- **Repositories** isolate persistence for local files, Delta tables, DuckDB, and SQLite.
- **FastAPI dependency injection** wires services to their engines and repositories.
- AI planning and chat services send a request to the configured provider, validate the proposed plan operations, and save accepted plan changes.
- Cleaning can run synchronously or as a FastAPI background task. Background tasks execute in the API process; there is no separate durable task queue.

### Cleaning request flow

1. A controller receives a request and validates its input.
2. The relevant service loads dataset metadata and the current cleaning plan.
3. The plan validator checks that steps and referenced columns are valid.
4. The cleaning service passes the data and plan to the Pandas engine.
5. The engine executes enabled cleaning steps and records their results in a change log.
6. On apply, the backend saves cleaned output, writes a Silver Delta table, and records the run and table version.

### AI request flow

1. The chat or AI planning endpoint collects dataset context and the current plan.
2. The AI provider returns a plan or proposed plan operations.
3. The backend validates the proposed operations before saving them.
4. The user reviews the plan, previews it, and applies it separately.

AI-generated changes should be treated as suggestions: check the plan and preview to confirm the requested operation was interpreted correctly.

## Bronze, Silver, and Gold data layers

This project uses the **medallion architecture** to organize data into stages with increasing readiness for use.

### Bronze: original data

Bronze preserves the uploaded source file and a Bronze Delta table. The original CSV is stored under `data/bronze/` and is not changed by cleaning-plan operations. Keeping the original supports comparison and repeatable cleaning.

### Silver: cleaned data

Silver contains data produced by applying the cleaning plan. The application stores a cleaned CSV for previewing and downloading, along with a Silver Delta table. Rows that fail configured validation rules can be stored in a separate rejected-rows CSV.

SQLite stores metadata such as dataset details, plans, and run records. Delta table versions record table changes; plan versions and run history help track application-level changes.

### Gold: analytics-ready data

Gold is built from the cleaned Silver CSV into a per-dataset DuckDB database. The current analytics interface supports:

- Counts of rows or values
- Counts of distinct values
- Sums and averages of numeric values
- Optional grouping by a column, such as city or department

Gold records the Silver version it was built from. If Silver changes, Gold is marked stale and should be refreshed before querying it.

**Implementation detail:** Gold is currently a DuckDB analytics database, not a Delta Gold table. Spark is used to write Bronze and Silver Delta tables. The cleaning transformations themselves currently run in pandas.

## Data engineering concepts

The project demonstrates several data engineering ideas:

- **ETL:** Read source files, transform and validate records, and write cleaned outputs.
- **Medallion architecture:** Separate raw Bronze, cleaned Silver, and analytics-ready Gold stages.
- **Data profiling and quality checks:** Inspect columns, missing values, duplicates, and inferred data types before cleaning.
- **Schema and type handling:** Explicitly cast values rather than relying only on CSV reader inference.
- **Validation and rejected records:** Keep rows failing configured rules separate for review.
- **Lineage and reproducibility:** Preserve the source file, version cleaning plans, record runs, and associate Gold analytics with a Silver version.
- **Lakehouse storage:** Use Delta tables for Bronze and Silver persistence while retaining CSV exports.
- **Analytical querying:** Use DuckDB to run SQL-backed aggregations on cleaned data.

## Technology stack

| Area | Technology |
| --- | --- |
| Frontend | Angular, TypeScript |
| API | FastAPI, Pydantic |
| Cleaning and profiling | pandas |
| Lakehouse tables | PySpark, Delta Lake |
| Analytics | DuckDB |
| Metadata and run history | SQLite |
| Optional AI | Groq API |

## Local setup

### Requirements

- Python 3.11 or newer
- Node.js and npm
- Java 17, 21, or 25 for Spark and Delta
- Git

Java 17 is recommended for local development. On macOS with Homebrew:

```bash
brew install openjdk@17
export JAVA_HOME="$(brew --prefix openjdk@17)/libexec/openjdk.jdk/Contents/Home"
export PATH="$JAVA_HOME/bin:$PATH"
```

The backend can also locate a Homebrew Java 17 installation on macOS. On other platforms, install a supported JDK and set `JAVA_HOME` to its location.

### 1. Clone the repository

```bash
git clone https://github.com/deyRohit91/csv-ai-cleaner.git
cd csv-ai-cleaner
```

### 2. Install and start the backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create `backend/.env` to configure the application. AI is optional:

```dotenv
# Optional: enables Groq-backed AI planning and chat.
GROQ_API_KEY=your_groq_api_key

# Keep false unless you want redacted dataset examples included in AI requests.
AI_SEND_SAMPLES=false

# Optional local settings:
DATA_DIR=./data
CORS_ORIGINS=http://localhost:4200
```

Do not commit API keys or other secrets.

Start the backend from the `backend` directory:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API health endpoint is `http://localhost:8000/api/v1/health`. Interactive API documentation is available at `http://localhost:8000/docs`.

### 3. Install and start the frontend

Open another terminal from the repository root:

```bash
cd frontend
npm ci
npm start
```

Open `http://localhost:4200`. The frontend is configured to call the backend at `http://localhost:8000/api/v1`.

## Configuration

Settings can be provided through environment variables or `backend/.env`.

| Setting | Default | Description |
| --- | --- | --- |
| `DATA_DIR` | `./data` | Local directory for dataset files, tables, analytics, and metadata |
| `MAX_UPLOAD_MB` | `500` | Maximum accepted upload size |
| `CORS_ORIGINS` | `http://localhost:4200` | Allowed frontend origins |
| `SPARK_MASTER` | `local[2]` | Spark master used for local processing |
| `SPARK_SHUFFLE_PARTITIONS` | `4` | Spark shuffle partition setting |
| `GROQ_API_KEY` | Empty | Enables optional AI features when set |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model name |
| `AI_SEND_SAMPLES` | `false` | Whether redacted dataset examples may be sent to the AI provider |
| `AI_MAX_SAMPLE_ROWS` | `15` | Maximum example rows included when sample sharing is enabled |

The application stores data locally by default. AI requests go to the configured AI provider. Dataset row samples are disabled by default; review your data-handling requirements before enabling sample sharing.

## Development and tests

Run the backend test suite:

```bash
cd backend
source .venv/bin/activate
python -m pytest
```

Build the frontend:

```bash
cd frontend
npm run build
```

Run frontend tests:

```bash
cd frontend
npm test
```

## Current scope and limitations

- The application is designed for local development and single-machine use.
- Cleaning and profiling currently use pandas and load the dataset into memory. The configured upload limit does not guarantee that every file up to that size will fit in available memory.
- Spark is used for Delta persistence, but the cleaning transformations have not been migrated to a distributed Spark engine.
- Cleaning runs can use FastAPI background tasks, but the application does not currently use a separate durable task queue or multi-worker orchestration system.
- Gold currently supports a focused set of aggregations, not a general-purpose BI layer or a set of prebuilt business marts.
- CSV files do not preserve pandas dtype metadata. Use the app’s after-plan inspection to verify pandas dtypes rather than relying on how another CSV reader infers them.

## License

Add license information here if the repository is distributed under an open-source license.
