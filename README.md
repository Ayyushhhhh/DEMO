# Prakshepan NL2SQL Intelligence Engine

**Natural Language to SQL pipeline for Sikkim landslide prediction data.**  
Ask questions in plain English and get SQL queries, results, and natural language answers with full pipeline visualization.

## Architecture

```
User Question
     |
 [Agent 0] Input Guardrails ─── SQL injection, prompt injection, length check
     |
 [Agent 1] Query Understanding ── Phase A: Deterministic (fuzzy matching, intent, groups)
     |                            Phase B: LLM Chain-of-Thought (1 call)
     |
 [Agent 2] Schema Pruner ──────── BM25 + priority injection (Zero LLM)
     |
 [Agent 3] SQL Generator ─────── Complexity-adaptive prompts (1 LLM call)
     |
 [Validator] 5-Pass Validator ─── AST → Safety → Schema → Types → Ranges (Zero LLM)
     |
 [Agent 4] Self-Correction ────── Triggered only on validation failure (max 2 retries)
     |
 [Executor] SQL Execution ─────── Local SQLite (read-only)
     |
 [Agent 5] Answer Synthesizer ─── LLM natural language generation (1 call)
     |
   Answer + Pipeline Trace
```

## Features

- **6-Agent Pipeline**: Each step is traced and visible in the dashboard
- **Pipeline Visualization**: Click through each agent to see inputs, processing, and outputs
- **Zero LLM for 3/6 agents**: Guardrails, Pruner, and Validator use deterministic algorithms
- **5-Pass SQL Validation**: AST parsing, safety whitelist, schema conformance, type safety, value range checks
- **Fuzzy Matching**: Jaro-Winkler entity resolution with business-aware scoring
- **Auto-Correction**: Column sanitizer + SQL refiner for self-healing queries

## Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Set Up Environment
```bash
cp .env.example .env
# Edit .env and add your Groq API key from https://console.groq.com
```

### 3. Build the Database
```bash
python build_db.py
```

### 4. Run
```bash
python app.py
# or
uvicorn app:app --host 0.0.0.0 --port 8000
```

### 5. Open Dashboard
Navigate to `http://localhost:8000`

## Deploy on Render

1. Push to GitHub
2. Create a new Web Service on [Render](https://render.com)
3. Connect your repo
4. Set environment variable `GROQ_API_KEY` in Render dashboard
5. Render will auto-detect `render.yaml` and deploy

## Tech Stack

| Component | Technology |
|-----------|------------|
| Backend | FastAPI + Python 3.12 |
| LLM | Groq AI (llama-3.1-8b-instant) |
| Database | SQLite (local, read-only) |
| SQL Parsing | sqlglot (AST-level validation) |
| Fuzzy Match | Jaro-Winkler (jellyfish) |
| Frontend | Vanilla HTML/CSS/JS |
| Deployment | Render |

## Project Structure

```
├── app.py                  # Unified FastAPI application
├── config.py               # Configuration (Groq API, pipeline params)
├── build_db.py             # Database builder from SQL dump
├── render.yaml             # Render deployment config
├── requirements.txt        # Python dependencies
├── .env.example            # Environment template
│
├── core/                   # Pipeline agents
│   ├── input_guardrails.py     # Agent 0: Security gate
│   ├── query_understanding.py  # Agent 1: NL decomposition
│   ├── schema_pruner.py        # Agent 2: BM25 column selection
│   ├── sql_generator.py        # Agent 3: LLM SQL generation
│   ├── sql_validator.py        # 5-pass deterministic validator
│   ├── sql_refiner.py          # Agent 4: Self-correction loop
│   ├── answer_synthesizer.py   # Agent 5: NL answer generation
│   ├── column_sanitizer.py     # Column name auto-fixer
│   ├── local_sql_executor.py   # Local SQLite executor
│   └── session_manager.py      # Conversation context
│
├── models/
│   └── llm_manager.py         # Groq API wrapper
│
├── utils/
│   └── fuzzy_matcher.py       # Jaro-Winkler + Levenshtein
│
├── data/
│   ├── column_metadata.json   # Schema metadata (columns, types, synonyms)
│   └── landslide.db           # SQLite database (built by build_db.py)
│
├── static/
│   └── index.html             # Pipeline visualization dashboard
│
└── dummy_data/
    └── predictions.db.sql     # Source SQL dump (not committed)
```

## Sample Queries

- "Which district has the highest landslide risk?"
- "Show top 5 dangerous areas in Sikkim"
- "Compare risk between Gangtok and Namchi"
- "Average landslide probability per district"
- "How many high risk points in Sikkim?"
- "What is the elevation of areas with probability > 0.8?"

## License

Personal project for demonstration purposes.
