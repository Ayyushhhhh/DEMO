"""
NL2SQL Prakshepan — Interview Demo Application.

ARCHITECTURE:
  6-Agent NL2SQL Pipeline with full pipeline trace visualization.
  
  User Query → [Guardrails] → [Understanding] → [Pruning] → [Generation]
            → [Validation] → [Refinement] → [Execution] → [Synthesis] → Answer

  Every step is traced and returned to the frontend for interview demonstration.
"""
import json
import re
import time
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Optional

from config import Config

from core.query_understanding import QueryUnderstandingEngine
from core.sql_generator import SQLGenerator
from core.answer_synthesizer import AnswerSynthesizer
from core.input_guardrails import input_guardrails
from core.schema_pruner import SchemaPruner
from core.sql_validator import validate_sql
from core.sql_refiner import SQLRefiner
from core.column_sanitizer import sanitize_columns
from core.local_sql_executor import LocalSQLExecutor
from core.session_manager import (
    session_manager, detect_follow_up, extract_entities,
    needs_clarification, generate_follow_up_suggestions,
)

# ── Logging ──────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger("nl2sql")

# ── FastAPI App ──────────────────────────────────────────────
app = FastAPI(
    title="NL2SQL Prakshepan",
    description="Landslide prediction NL2SQL with 6-agent pipeline visualization",
    version="4.0.0",
)

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.error(f"Unhandled error: {type(exc).__name__}: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "answer": "I encountered an unexpected error. Please try rephrasing your question.",
            "session_id": "",
            "follow_up_suggestions": [],
            "pipeline_trace": {},
        },
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# ── Core SQL Pipeline Components ─────────────────────────────
understanding_engine = QueryUnderstandingEngine()
generator = SQLGenerator()
executor = LocalSQLExecutor()
synthesizer = AnswerSynthesizer()
pruner = None  # Initialized after metadata load
refiner = SQLRefiner()

# ── Pre-warm model ───────────────────────────────────────────
from models.llm_manager import llm_manager
try:
    logger.info("Initializing Groq AI connection...")
    llm_manager.warmup()
except Exception as e:
    logger.warning(f"LLM init notice: {e}")

# ── State ────────────────────────────────────────────────────
app_state = {
    "schema_ddl": "",
    "schema_loaded": False,
    "col_names": [],
    "column_metadata": [],
    "column_types": {},
}

@app.on_event("startup")
async def load_metadata():
    """Load schema metadata on startup."""
    global pruner
    metadata_path = Path(__file__).parent / "data" / "column_metadata.json"
    if metadata_path.exists():
        with open(metadata_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        col_metadata = data.get("columns", [])
        
        col_defs = []
        app_state["col_names"] = []
        for c in col_metadata:
            app_state["col_names"].append(c["name"])
            col_defs.append(f"{c['name']} {c.get('type', 'TEXT')}")
            app_state["column_types"][c["name"].lower()] = c.get("type", "text").upper()
            
        app_state["schema_ddl"] = "CREATE TABLE prediction (\n  " + ",\n  ".join(col_defs) + "\n);\n"
        app_state["column_metadata"] = col_metadata
        app_state["schema_loaded"] = True
        
        understanding_engine.set_column_metadata(col_metadata, {})
        
        # Initialize schema pruner
        try:
            pruner = SchemaPruner(str(metadata_path))
            logger.info("Schema pruner initialized.")
        except Exception as e:
            logger.warning(f"Schema pruner init failed: {e}")
        
        logger.info("Schema loaded successfully.")
    else:
        logger.error("data/column_metadata.json not found! SQL Generation will fail.")

# ── Serve Frontend ───────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    """Serve the pipeline visualization dashboard."""
    html_path = Path(__file__).parent / "static" / "index.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>Dashboard not found</h1>", status_code=404)

# ── Request/Response Models ──────────────────────────────────
class QueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = None

class QueryResponse(BaseModel):
    answer: str
    session_id: str = ""
    follow_up_suggestions: list[str] = Field(default_factory=list)
    pipeline_trace: dict = Field(default_factory=dict)

# ═══════════════════════════════════════════════════════════════
#  CHATBOT LAYER — Pure overlay, ZERO SQL pipeline modifications
# ═══════════════════════════════════════════════════════════════

SYSTEM_NAME = "Prakshepan Intelligence Engine"

_GREETING_PATTERNS = [
    r"^(hi|hello|hey|good\s*(morning|afternoon|evening)|namaste|greetings)\s*[!.?]*$",
    r"^(howdy|hola|sup|yo)\s*[!.?]*$",
]
_THANKS_PATTERNS = [
    r"(thank|thanks|thankyou|thank\s*you|thnx|thx|dhanyavaad|shukriya)",
    r"^(great|awesome|perfect|wonderful|excellent|nice|good\s*job|well\s*done)\s*[!.?]*$",
]
_HELP_PATTERNS = [
    r"^(help|what\s*can\s*you\s*do|what\s*do\s*you\s*do|how\s*to\s*use|guide|tutorial)",
    r"(what\s*(kind|type)\s*of\s*questions?\s*can\s*(i|you))",
]
_CHITCHAT_PATTERNS = [
    r"^(who\s*are\s*you|what\s*are\s*you|your\s*name|what\s*is\s*your\s*name)",
    r"^(how\s*are\s*you|what'?s\s*up|how\s*do\s*you\s*work)",
]
_GOODBYE_PATTERNS = [
    r"^(bye|goodbye|good\s*bye|see\s*you|take\s*care|ciao|adios)\s*[!.?]*$",
]
_CORRIDOR_PATTERNS = [
    r"(convoy|corridor|route|path|road|highway)\s.*(from|between|along)",
    r"(from\s+\w+\s+to\s+\w+).*(risk|prediction|landslide|danger)",
    r"(along\s+the\s+\w+).*(risk|prediction|landslide)",
]
_OUT_OF_SCOPE_PATTERNS = [
    r"(weather\s*forecast|stock\s*market|cricket|football|movie|song|recipe|joke)",
    r"(write\s*(me\s+)?a\s*(poem|essay|story|code|program))",
    r"(what\s*is\s*the\s*capital|who\s*is\s*the\s*president|population\s*of)",
    r"(translate|convert\s*\d+\s*(kg|km|miles|celsius|fahrenheit))",
]

GREETING_RESPONSE = (
    f"Hello! I'm the {SYSTEM_NAME} -- your landslide risk analysis assistant. "
    "You can ask me questions about landslide predictions, risk probabilities, "
    "and geographic risk analysis across different districts and tehsils.\n\n"
    "Here are some things you can ask:\n"
    '- "What is the landslide probability in Gangtok?"\n'
    '- "Which tehsil has the highest risk?"\n'
    '- "Show me all high-risk areas in Namchi district"\n'
    '- "Compare risk between Gangtok and Mangan"\n\n'
    "How can I help you today?"
)
THANKS_RESPONSE = (
    "You're welcome! Feel free to ask more questions about landslide predictions "
    "and risk analysis anytime. I'm here to help!"
)
HELP_RESPONSE = (
    f"I'm the {SYSTEM_NAME}. I analyze landslide prediction data and answer "
    "your questions in plain English. Here's what I can do:\n\n"
    "Risk Analysis: \"What is the landslide risk in Mangan?\"\n"
    "Geographic Queries: \"Which district has the most predictions?\"\n"
    "Comparisons: \"Compare risk between Gangtok and Namchi\"\n"
    "Filtering: \"Show all tehsils with probability above 80%\"\n"
    "Temporal: \"Landslide predictions for today\"\n"
    "Risk Levels: \"Show me moderate risk areas\"\n\n"
    "Just type your question in plain English!"
)
IDENTITY_RESPONSE = (
    f"I'm the {SYSTEM_NAME}, a natural language query system for landslide "
    "risk prediction data. I convert your questions into database queries "
    "and return easy-to-understand answers about landslide risks across "
    "different regions in Sikkim. Ask me anything about landslide predictions!"
)
GOODBYE_RESPONSE = (
    "Goodbye! Stay safe and feel free to come back anytime you need "
    "landslide risk analysis. Take care!"
)


def _detect_conversational_intent(text: str, session=None) -> Optional[str]:
    """Detect non-data conversational intents."""
    t = text.lower().strip()
    t_clean = re.sub(r'[^\w\s]', '', t).strip()

    for pat in _GREETING_PATTERNS:
        if re.match(pat, t_clean, re.IGNORECASE):
            return GREETING_RESPONSE
    for pat in _THANKS_PATTERNS:
        if re.match(pat, t_clean, re.IGNORECASE):
            return THANKS_RESPONSE
    for pat in _HELP_PATTERNS:
        if re.search(pat, t_clean, re.IGNORECASE):
            return HELP_RESPONSE
    for pat in _CHITCHAT_PATTERNS:
        if re.search(pat, t_clean, re.IGNORECASE):
            return IDENTITY_RESPONSE
    for pat in _GOODBYE_PATTERNS:
        if re.match(pat, t_clean, re.IGNORECASE):
            return GOODBYE_RESPONSE

    for pat in _CORRIDOR_PATTERNS:
        if re.search(pat, t, re.IGNORECASE):
            known_places = ["gangtok", "namchi", "mangan", "gyalshing", "pakyong", 
                           "soreng", "nathula", "rangpo", "ravangla", "chungthang"]
            found = [p.title() for p in known_places if p in t]
            place_str = " and ".join(found) if found else "the mentioned areas"
            return (
                f"Route/corridor-based analysis requires spatial geometry data which "
                f"isn't available in the current prediction system.\n\n"
                f"However, I can show you landslide predictions for {place_str} individually! "
                f"Try asking:\n"
                f'- "Show high risk areas in {found[0] if found else "Gangtok"}"\n'
                f'- "Compare risk between {found[0] if found else "Gangtok"} and {found[1] if len(found) > 1 else "Namchi"}"'
            )

    for pat in _OUT_OF_SCOPE_PATTERNS:
        if re.search(pat, t, re.IGNORECASE):
            return (
                "I'm specifically designed for landslide risk prediction analysis. "
                "I can't help with that topic, but I'd be happy to answer questions about:\n"
                "- Landslide predictions and probabilities\n"
                "- Risk levels across districts and tehsils\n"
                "- Geographic risk comparisons\n\n"
                "What would you like to know about landslide risks?"
            )

    clarification = needs_clarification(t, session)
    if clarification:
        return clarification

    DATA_WORDS = {
        "districts", "tehsils", "states", "predictions", "landslide", "landslides",
        "probability", "risk", "dangerous", "safe", "gangtok", "namchi", "mangan",
        "pakyong", "gyalshing", "soreng", "sikkim", "high", "moderate", "medium",
        "low", "today", "total", "count", "average", "compare", "points",
    }
    if len(t_clean.split()) <= 1 and t_clean not in DATA_WORDS:
        if session and session.turns:
            return None
        return (
            "I didn't quite understand that. Could you ask a complete question about "
            "landslide predictions? For example:\n"
            '- "What is the landslide risk in Gangtok?"\n'
            '- "Show me high risk areas in Sikkim"\n'
            '- "How many moderate risk points in Namchi?"'
        )

    return None


# ── API Route — Full Pipeline with Trace ─────────────────────
@app.post("/api/prakshepan-nl2sql", response_model=QueryResponse)
async def query_endpoint(req: QueryRequest):
    """
    Full NL2SQL Pipeline with trace data for interview demonstration.
    
    Layer 1 (Chatbot): Intent detection, follow-up resolution, clarification
    Layer 2 (SQL Pipeline): Guardrails → Understanding → Pruning → Generation
                          → Validation → Refinement → Execution → Synthesis
    Layer 3 (Chatbot): Response enrichment, follow-up suggestions
    """
    total_start = time.time()
    pipeline_trace = {}
    question = req.query.strip()
    
    if not question:
        raise HTTPException(400, "Query cannot be empty")

    # ── Agent 0: Security Gate ───────────────────────────────
    guard = input_guardrails.validate(question)
    pipeline_trace["guardrails"] = {
        "safe": guard["safe"],
        "sanitized_query": guard["sanitized_query"],
        "blocked_reason": guard.get("blocked_reason"),
        "time_ms": 0,
    }
    
    if not guard["safe"]:
        return QueryResponse(
            answer=guard["blocked_reason"],
            session_id="",
            follow_up_suggestions=[],
            pipeline_trace=pipeline_trace,
        )
    question = guard["sanitized_query"]

    # ── Session Management ───────────────────────────────────
    session = session_manager.get_or_create(req.session_id)
    sid = session.session_id

    # ═══ LAYER 1: CHATBOT PRE-PROCESSING ═════════════════════
    conv_response = _detect_conversational_intent(question, session)
    if conv_response:
        session_manager.add_turn(sid, question, conv_response)
        return QueryResponse(
            answer=conv_response,
            session_id=sid,
            follow_up_suggestions=["Show me landslide predictions", "Which district has the highest risk?", "Help"],
            pipeline_trace=pipeline_trace,
        )

    follow_up = detect_follow_up(question, session)
    enriched_question = question
    if follow_up["is_follow_up"]:
        enriched_question = f"{question} {follow_up['enriched_context']}"

    # ═══ LAYER 2: SQL PIPELINE ════════════════════════════════
    if not app_state["schema_loaded"]:
        raise HTTPException(500, "Schema metadata not loaded on startup")

    logger.info(f"[{sid}] Processing data query: {question}")

    # ── Agent 1: Query Understanding ─────────────────────────
    a1_start = time.time()
    plan = await understanding_engine.understand(enriched_question)
    a1_time = int((time.time() - a1_start) * 1000)
    
    pipeline_trace["agent1_understanding"] = {
        "expanded_query": plan.get("expanded_query", ""),
        "intent": plan.get("intent_types", []),
        "groups": plan.get("target_groups", []),
        "fuzzy_matches": plan.get("fuzzy_matches", {}),
        "business_hints": plan.get("business_hints", []),
        "reasoning": plan.get("reasoning", ""),
        "resolved": plan.get("resolved_question", ""),
        "target_columns": plan.get("target_columns", []),
        "filter_conditions": plan.get("filter_conditions", []),
        "aggregation": plan.get("aggregation"),
        "group_by": plan.get("group_by"),
        "order_by": plan.get("order_by"),
        "limit": plan.get("limit"),
        "semantic_conditions": plan.get("semantic_conditions", []),
        "decomposed_parts": plan.get("decomposed_parts", []),
        "cot_prompt": plan.get("_cot_prompt", ""),
        "llm_raw": plan.get("_llm_raw", ""),
        "time_ms": a1_time,
    }

    # ── Agent 2: Schema Pruning ──────────────────────────────
    a2_start = time.time()
    if pruner:
        prune_result = pruner.prune(enriched_question, plan)
        pruned_ddl = prune_result["schema_ddl"]
        pruned_names = prune_result["selected_names"]
    else:
        pruned_ddl = app_state["schema_ddl"]
        pruned_names = app_state["col_names"]
        prune_result = {"selected_columns": [], "groups_used": [], "total_columns": len(app_state["col_names"])}
    a2_time = int((time.time() - a2_start) * 1000)
    
    pipeline_trace["agent2_pruner"] = {
        "columns": pruned_names,
        "selected": len(pruned_names),
        "total": prune_result.get("total_columns", len(app_state["col_names"])),
        "groups": prune_result.get("groups_used", []),
        "schema_ddl": pruned_ddl,
        "time_ms": a2_time,
    }

    # ── Agent 3: SQL Generation ──────────────────────────────
    # Classify complexity for adaptive prompting
    complexity = understanding_engine.classify_complexity(
        enriched_question, plan.get("intent_types", [])
    )
    
    a3_start = time.time()
    gen_result = await generator.generate(
        original_query=enriched_question,
        resolved_question=plan.get("resolved_question", enriched_question),
        schema_ddl=pruned_ddl,
        table_name="prediction",
        enum_values="",
        reasoning=plan.get("reasoning", ""),
        target_columns=plan.get("target_columns"),
        filter_conditions=plan.get("filter_conditions"),
        aggregation=plan.get("aggregation"),
        group_by=plan.get("group_by"),
        order_by=plan.get("order_by"),
        limit=plan.get("limit"),
        business_hints=[],
        rlaif_rules="",
        valid_column_names=pruned_names,
        sample_rows=[],
        intent_types=plan.get("intent_types", []),
        complexity=complexity,
        semantic_hints=plan.get("semantic_conditions", []),
        column_metadata=app_state["column_metadata"],
        column_profiles={}
    )
    sql = gen_result["sql"]
    a3_time = int((time.time() - a3_start) * 1000)
    
    pipeline_trace["agent3_generator"] = {
        "complexity": complexity,
        "model": gen_result.get("model_used", Config.GROQ_MODEL),
        "prompt_sent": gen_result.get("prompt_used", ""),
        "llm_raw_output": gen_result.get("raw_output", ""),
        "sql_generated": sql,
        "output_type": gen_result.get("output_type", "ROWS"),
        "time_ms": a3_time,
    }

    # ── Column Sanitizer (between Agent 3 and Validator) ─────
    sanitized_sql, sanitize_corrections = sanitize_columns(
        sql, set(pruned_names), "prediction"
    )
    if sanitize_corrections:
        sql = sanitized_sql
        logger.info(f"Column sanitizer applied {len(sanitize_corrections)} fixes")

    # ── 5-Pass Validator ─────────────────────────────────────
    valid_columns_set = {c.lower() for c in app_state["col_names"]}
    valid_tables_set = {"prediction", "geo_states", "geo_districts", "geo_tehsils", "location_points"}
    pruned_set = {c.lower() for c in pruned_names}

    val_result = validate_sql(
        sql, valid_columns_set, valid_tables_set,
        column_types=app_state["column_types"],
        pruned_columns=pruned_set,
    )

    pipeline_trace["validation"] = {
        "passed": val_result.passed,
        "pass_number": val_result.pass_number,
        "error": val_result.error,
        "corrections": val_result.corrections + sanitize_corrections,
    }

    if val_result.passed and val_result.fixed_sql:
        sql = val_result.fixed_sql

    # ── Agent 4: Self-Correction Refiner (if validation failed) ──
    refiner_trace = {"triggered": False}
    if not val_result.passed:
        def _validate_fn(s):
            return validate_sql(s, valid_columns_set, valid_tables_set,
                              column_types=app_state["column_types"],
                              pruned_columns=pruned_set)
        
        refine_result = await refiner.refine(
            failed_sql=sql,
            error=val_result.error,
            pass_number=val_result.pass_number,
            question=enriched_question,
            schema_ddl=pruned_ddl,
            table_name="prediction",
            column_names=pruned_names,
            validate_fn=_validate_fn,
        )
        
        refiner_trace = {
            "triggered": True,
            "fixed": refine_result.get("fixed", False),
            "attempts": refine_result.get("attempts", 0),
            "errors": refine_result.get("errors", []),
        }
        
        if refine_result.get("fixed"):
            sql = refine_result["sql"]
    
    pipeline_trace["agent4_refiner"] = refiner_trace
    logger.info(f"[{sid}] Final SQL: {sql}")

    # ── Execution ────────────────────────────────────────────
    exec_start = time.time()
    exec_result = executor.execute(sql)
    exec_time = int((time.time() - exec_start) * 1000)

    pipeline_trace["execution"] = {
        "success": exec_result.get("success", False),
        "row_count": exec_result.get("row_count", 0),
        "time_ms": exec_time,
        "error": exec_result.get("error"),
        "connection": "Local SQLite",
    }

    # ── Agent 5: Answer Synthesis ────────────────────────────
    synth_start = time.time()
    answer = await synthesizer.synthesize(
        question=question,
        sql=sql,
        results=exec_result,
        use_llm=True
    )
    synth_time = int((time.time() - synth_start) * 1000)

    pipeline_trace["agent5_synthesizer"] = {
        "time_ms": synth_time,
    }

    # ═══ LAYER 3: CHATBOT POST-PROCESSING ════════════════════
    entities = extract_entities(question)
    suggestions = generate_follow_up_suggestions(question, answer, entities)
    session_manager.add_turn(sid, question, answer, sql, entities)

    total_time = int((time.time() - total_start) * 1000)
    pipeline_trace["total_time_ms"] = total_time

    # Also return SQL and results at top level for backward compat
    pipeline_trace["sql"] = sql
    pipeline_trace["results"] = exec_result

    return QueryResponse(
        answer=answer,
        session_id=sid,
        follow_up_suggestions=suggestions,
        pipeline_trace=pipeline_trace,
    )

# ── Health Check ─────────────────────────────────────────────
@app.get("/health")
async def health():
    db_stats = executor.get_stats()
    return {
        "status": "ok",
        "schema_loaded": app_state["schema_loaded"],
        "active_sessions": session_manager.active_count,
        "database": db_stats,
        "llm_model": Config.GROQ_MODEL,
    }

# ── Database Stats ───────────────────────────────────────────
@app.get("/api/db-stats")
async def db_stats():
    return executor.get_stats()

# ── Run ──────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=Config.HOST, port=Config.PORT)
