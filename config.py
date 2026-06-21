"""
NL2SQL Prakshepan — Configuration
Interview showcase deployment using Groq AI.
"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # ── Groq AI ────────────────────────────────────────────
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

    # ── Generation Parameters ────────────────────────────────────
    COT_TEMPERATURE = 0.1       # Slight creativity for Chain-of-Thought
    SQL_TEMPERATURE = 0.0       # Fully deterministic SQL generation
    REFINER_TEMPERATURE = 0.0   # Deterministic corrections

    COT_NUM_CTX = 8192          # Context for Agent 1 (CoT decomposition)
    SQL_NUM_CTX = 4096          # Context for Agent 3 (SQL generation)
    REFINER_NUM_CTX = 4096      # Context for Agent 4 (self-correction)
    CRITIC_NUM_CTX = 2048       # Context for offline critic

     # ── Schema Pruning ───────────────────────────────────────────
    # 58 prediction cols + 4 geo lookup tables — need room for JOIN columns
    PRUNE_BASE_BUDGET = 30      # Generous base for multi-table schema
    PRUNE_MAX_BUDGET = 50       # Budget includes geo table columns for JOINs
    PRUNE_MANDATORY_COLS = [
        "id", "prediction_date", "prediction", "landslide_probability",
        "state_id", "district_id", "tehsil_id", "location_id",
    ]

    # ── Risk Classification Thresholds (DASHBOARD GROUND TRUTH) ─
    # These MUST match the dashboard cutoffs exactly.
    # All other files reference these — never hardcode thresholds elsewhere.
    RISK_LOW_MAX = 0.55         # probability <= 0.55 → LOW Risk
    RISK_MODERATE_MIN = 0.55    # probability > 0.55  → MODERATE Risk
    RISK_MODERATE_MAX = 0.80    # probability < 0.80  → MODERATE Risk
    RISK_HIGH_MIN = 0.80        # probability >= 0.80 → HIGH Risk

    # ── Multi-Table Schema ───────────────────────────────────────
    PRIMARY_TABLE = "prediction"
    GEO_TABLES = ["geo_states", "geo_districts", "geo_tehsils", "location_points"]

    # ── SQL Execution Safety ─────────────────────────────────────
    QUERY_TIMEOUT_SECONDS = 30
    MAX_RESULT_ROWS = 10_000
    MAX_REFINER_RETRIES = 2

    # ── Input Guardrails ─────────────────────────────────────────
    MAX_QUERY_LENGTH = 500

    # ── Cache Settings ───────────────────────────────────────────
    CACHE_MAX_SIZE = 500
    CACHE_TTL_SECONDS = 3600

    # ── Server Settings ──────────────────────────────────────────
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "8000"))
