"""
Local SQL Executor — runs validated SQL against a local SQLite database.
Replaces RemoteSQLExecutor for standalone deployment.
"""
import os
import time
import sqlite3
import logging

logger = logging.getLogger("nl2sql.local_executor")

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "landslide.db")


class LocalSQLExecutor:
    """Execute SQL queries against the local SQLite database."""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or DB_PATH
        if os.path.exists(self.db_path):
            logger.info(f"Local SQLite DB ready: {self.db_path}")
        else:
            logger.warning(f"Database not found at {self.db_path} — run build_db.py first")

    def execute(self, sql: str, timeout: int = 30) -> dict:
        """
        Execute a SELECT query against the local SQLite database.
        Returns the same format as RemoteSQLExecutor for pipeline compatibility.
        """
        start = time.time()

        if not os.path.exists(self.db_path):
            return {
                "success": False, "columns": [], "rows": [], "row_count": 0,
                "execution_time_ms": 0,
                "error": f"Database not found at {self.db_path}. Run: python build_db.py",
            }

        try:
            conn = sqlite3.connect(self.db_path, timeout=timeout)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute(sql)
            raw_rows = cursor.fetchall()

            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            rows = [dict(row) for row in raw_rows]
            row_count = len(rows)

            conn.close()

            elapsed = int((time.time() - start) * 1000)
            logger.info(f"Local Executor: {row_count} rows in {elapsed}ms")

            return {
                "success": True,
                "columns": columns,
                "rows": rows,
                "row_count": row_count,
                "execution_time_ms": elapsed,
                "error": None,
            }

        except sqlite3.OperationalError as e:
            elapsed = int((time.time() - start) * 1000)
            error_msg = f"SQL Error: {e}"
            logger.error(error_msg)
            return {
                "success": False, "columns": [], "rows": [], "row_count": 0,
                "execution_time_ms": elapsed, "error": error_msg,
            }
        except Exception as e:
            elapsed = int((time.time() - start) * 1000)
            logger.error(f"Execution failed: {e}")
            return {
                "success": False, "columns": [], "rows": [], "row_count": 0,
                "execution_time_ms": elapsed, "error": str(e),
            }

    def get_table_preview(self, table_name: str, limit: int = 10) -> dict:
        """Preview a table's first N rows."""
        return self.execute(f"SELECT * FROM {table_name} LIMIT {limit}")

    def get_stats(self) -> dict:
        """Get database statistics for the dashboard."""
        if not os.path.exists(self.db_path):
            return {"error": "Database not found"}
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            stats = {}
            for table in ["prediction", "geo_states", "geo_districts", "geo_tehsils", "location_points"]:
                try:
                    cursor.execute(f"SELECT COUNT(*) FROM {table}")
                    stats[table] = cursor.fetchone()[0]
                except Exception:
                    stats[table] = 0
            conn.close()
            return stats
        except Exception as e:
            return {"error": str(e)}
