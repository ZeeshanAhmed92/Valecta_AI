"""
Database utility functions for PostgreSQL/Aurora interactions.
"""

from __future__ import annotations

import os
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from datetime import datetime

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor, execute_values
    from psycopg2.pool import SimpleConnectionPool
except ImportError:
    psycopg2 = None
    RealDictCursor = None
    execute_values = None
    SimpleConnectionPool = None

from dotenv import load_dotenv

load_dotenv()


@dataclass
class DatabaseConfig:
    """Database connection configuration."""
    host: str
    port: int = 5432
    database: str = "valecta"
    user: str = "postgres"
    password: Optional[str] = None
    sslmode: str = "require"
    pool_min_conn: int = 1
    pool_max_conn: int = 10

    @classmethod
    def from_env(cls) -> DatabaseConfig:
        """Create config from environment variables."""
        return cls(
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", "5432")),
            database=os.getenv("DB_NAME", "valecta"),
            user=os.getenv("DB_USER", "postgres"),
            password=os.getenv("DB_PASSWORD"),
            sslmode=os.getenv("DB_SSLMODE", "require"),
            pool_min_conn=int(os.getenv("DB_POOL_MIN", "1")),
            pool_max_conn=int(os.getenv("DB_POOL_MAX", "10")),
        )

    def connection_string(self) -> str:
        """Generate PostgreSQL connection string."""
        return (
            f"host={self.host} port={self.port} dbname={self.database} "
            f"user={self.user} password={self.password} sslmode={self.sslmode}"
        )


def check_database_connection() -> tuple:
    # Type: (bool, Optional[str])
    """
    Check if database connection is available.
    
    Returns:
        Tuple of (is_connected: bool, error_message: Optional[str])
    """
    if psycopg2 is None:
        return False, "psycopg2 is not installed. Install with: pip install psycopg2-binary"
    
    try:
        config = DatabaseConfig.from_env()
        # Check if required config is present
        if not config.host or not config.database or not config.user:
            return False, "Database configuration incomplete. Check DB_HOST, DB_NAME, and DB_USER environment variables."
        
        # Try to create a test connection
        import psycopg2 as pg
        test_conn = pg.connect(
            host=config.host,
            port=config.port,
            database=config.database,
            user=config.user,
            password=config.password,
            sslmode=config.sslmode,
            connect_timeout=5
        )
        
        # Test a simple query
        with test_conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        
        test_conn.close()
        return True, None
    except Exception as e:
        error_msg = str(e)
        config = DatabaseConfig.from_env()  # Get config for error messages
        
        if "password" in error_msg.lower() or "authentication" in error_msg.lower():
            return False, "Database authentication failed. Check DB_PASSWORD."
        elif "could not translate host name" in error_msg.lower() or "timeout" in error_msg.lower() or "connection" in error_msg.lower():
            return False, f"Cannot connect to database at {config.host}:{config.port}. Check network connectivity and security groups."
        elif "does not exist" in error_msg.lower():
            return False, f"Database '{config.database}' does not exist. Create it first."
        else:
            return False, f"Database connection error: {error_msg}"


class DatabaseManager:
    """Manages database connections and operations."""

    def __init__(self, config: Optional[DatabaseConfig] = None):
        if psycopg2 is None:
            raise ImportError("psycopg2 is required. Install with: pip install psycopg2-binary")
        
        self.config = config or DatabaseConfig.from_env()
        self.pool: Optional[SimpleConnectionPool] = None

    def get_pool(self) -> SimpleConnectionPool:
        """Get or create connection pool."""
        if self.pool is None:
            self.pool = SimpleConnectionPool(
                self.config.pool_min_conn,
                self.config.pool_max_conn,
                self.config.connection_string()
            )
        return self.pool

    def get_connection(self):
        """Get a connection from the pool."""
        pool = self.get_pool()
        return pool.getconn()

    def return_connection(self, conn):
        """Return a connection to the pool."""
        pool = self.get_pool()
        pool.putconn(conn)

    def execute_query(self, query: str, params: Optional[tuple] = None, fetch: bool = True) -> List[Dict[str, Any]]:
        """Execute a SELECT query and return results."""
        conn = self.get_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query, params)
                if fetch:
                    return cursor.fetchall()
                return []
        finally:
            self.return_connection(conn)

    def execute_update(self, query: str, params: Optional[tuple] = None) -> int:
        """Execute an INSERT/UPDATE/DELETE query and return affected rows."""
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params)
                conn.commit()
                return cursor.rowcount
        except Exception:
            conn.rollback()
            raise
        finally:
            self.return_connection(conn)

    def execute_many(self, query: str, params_list: List[tuple]) -> int:
        """Execute a query multiple times with different parameters."""
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                execute_values(cursor, query, params_list)
                conn.commit()
                return cursor.rowcount
        except Exception:
            conn.rollback()
            raise
        finally:
            self.return_connection(conn)


# Project-related functions
def get_project_summary(db: DatabaseManager, project_id: str) -> Optional[Dict[str, Any]]:
    """Get project summary statistics for dashboard."""
    query = """
        SELECT * FROM project_summary WHERE project_id = %s
    """
    results = db.execute_query(query, (project_id,))
    return dict(results[0]) if results else None


def get_all_project_summaries(db: DatabaseManager, company_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Get all project summaries, optionally filtered by company."""
    if company_id:
        query = """
            SELECT * FROM project_summary WHERE company_id = %s ORDER BY project_name
        """
        return [dict(row) for row in db.execute_query(query, (company_id,))]
    else:
        query = """
            SELECT * FROM project_summary ORDER BY company_name, project_name
        """
        return [dict(row) for row in db.execute_query(query)]


def create_project(
    db: DatabaseManager,
    company_id: str,
    name: str,
    description: Optional[str] = None,
    created_by: Optional[str] = None
) -> str:
    """Create a new project and return its ID."""
    query = """
        INSERT INTO projects (company_id, name, description, created_by)
        VALUES (%s, %s, %s, %s)
        RETURNING id
    """
    result = db.execute_query(query, (company_id, name, description, created_by))
    return str(result[0]["id"])


def get_project_controls_summary(db: DatabaseManager, project_id: str) -> List[Dict[str, Any]]:
    """Get control assessment summary for a project."""
    query = """
        SELECT * FROM control_assessment_summary 
        WHERE project_id = %s 
        ORDER BY control_code
    """
    return [dict(row) for row in db.execute_query(query, (project_id,))]


def update_project_control(
    db: DatabaseManager,
    project_id: str,
    annex_control_id: str,
    status: str,
    risk_level: Optional[str] = None,
    risk_score: Optional[int] = None,
    implementation_status: Optional[str] = None,
    notes: Optional[str] = None,
    reviewed_by: Optional[str] = None
) -> int:
    """Update or create a project control assessment."""
    query = """
        INSERT INTO project_controls (
            project_id, annex_control_id, status, risk_level, risk_score,
            implementation_status, notes, last_reviewed_at, reviewed_by
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (project_id, annex_control_id)
        DO UPDATE SET
            status = EXCLUDED.status,
            risk_level = EXCLUDED.risk_level,
            risk_score = EXCLUDED.risk_score,
            implementation_status = EXCLUDED.implementation_status,
            notes = EXCLUDED.notes,
            last_reviewed_at = EXCLUDED.last_reviewed_at,
            reviewed_by = EXCLUDED.reviewed_by,
            updated_at = CURRENT_TIMESTAMP
    """
    return db.execute_update(
        query,
        (
            project_id, annex_control_id, status, risk_level, risk_score,
            implementation_status, notes, datetime.utcnow(), reviewed_by
        )
    )


def create_policy(
    db: DatabaseManager,
    project_id: str,
    name: str,
    s3_key: Optional[str] = None,
    url: Optional[str] = None,
    file_type: Optional[str] = None,
    file_size: Optional[int] = None,
    annex_control_id: Optional[str] = None,
    ai_detected: bool = False,
    ai_confidence: Optional[float] = None,
    uploaded_by: Optional[str] = None
) -> str:
    """Create a policy record and return its ID."""
    query = """
        INSERT INTO policies (
            project_id, name, s3_key, url, file_type, file_size,
            annex_control_id, ai_detected, ai_confidence, uploaded_by
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """
    result = db.execute_query(query, (
        project_id, name, s3_key, url, file_type, file_size,
        annex_control_id, ai_detected, ai_confidence, uploaded_by
    ))
    return str(result[0]["id"])


def create_evidence_item(
    db: DatabaseManager,
    project_id: str,
    annex_control_id: str,
    name: str,
    s3_key: str,
    file_type: Optional[str] = None,
    file_size: Optional[int] = None,
    ai_confidence: Optional[float] = None,
    ai_description: Optional[str] = None,
    uploaded_by: Optional[str] = None
) -> str:
    """Create an evidence item and return its ID."""
    query = """
        INSERT INTO evidence_items (
            project_id, annex_control_id, name, s3_key, file_type, file_size,
            ai_confidence, ai_description, uploaded_by
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """
    result = db.execute_query(query, (
        project_id, annex_control_id, name, s3_key, file_type, file_size,
        ai_confidence, ai_description, uploaded_by
    ))
    return str(result[0]["id"])


def get_annex_control_by_code(db: DatabaseManager, code: str) -> Optional[Dict[str, Any]]:
    """Get an annex control by its code (e.g., 'A.5.1')."""
    query = """
        SELECT * FROM annex_controls WHERE code = %s
    """
    results = db.execute_query(query, (code,))
    return dict(results[0]) if results else None


def get_all_annex_controls(db: DatabaseManager) -> List[Dict[str, Any]]:
    """Get all annex controls."""
    query = """
        SELECT * FROM annex_controls ORDER BY code
    """
    return [dict(row) for row in db.execute_query(query)]


def create_analysis_run(
    db: DatabaseManager,
    project_id: str,
    version: str,
    model_used: Optional[str] = None,
    created_by: Optional[str] = None
) -> str:
    """Create a new analysis run with version and return its ID."""
    query = """
        INSERT INTO analysis_runs (project_id, version, model_used, created_by)
        VALUES (%s, %s, %s, %s)
        RETURNING id
    """
    result = db.execute_query(query, (project_id, version, model_used, created_by))
    return str(result[0]["id"])


def get_project_versions(db: DatabaseManager, project_id: str) -> List[str]:
    """Get all versions for a project, sorted by version."""
    query = """
        SELECT version FROM analysis_runs
        WHERE project_id = %s
        ORDER BY 
            (string_to_array(version, '.')::int[])[1] DESC,
            (string_to_array(version, '.')::int[])[2] DESC,
            (string_to_array(version, '.')::int[])[3] DESC
    """
    results = db.execute_query(query, (project_id,))
    return [row["version"] for row in results]


def get_latest_version(db: DatabaseManager, project_id: str) -> Optional[str]:
    """Get the latest version for a project."""
    versions = get_project_versions(db, project_id)
    return versions[0] if versions else None


def update_analysis_run(
    db: DatabaseManager,
    run_id: str,
    status: str,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    total_cost: Optional[float] = None,
    error_message: Optional[str] = None
) -> int:
    """Update an analysis run."""
    query = """
        UPDATE analysis_runs
        SET status = %s,
            completed_at = CASE WHEN %s = 'completed' THEN CURRENT_TIMESTAMP ELSE completed_at END,
            input_tokens = COALESCE(%s, input_tokens),
            output_tokens = COALESCE(%s, output_tokens),
            total_cost = COALESCE(%s, total_cost),
            error_message = COALESCE(%s, error_message)
        WHERE id = %s
    """
    return db.execute_update(
        query,
        (status, status, input_tokens, output_tokens, total_cost, error_message, run_id)
    )


def delete_company_by_name(db: DatabaseManager, company_name: str) -> int:
    """
    Delete a company by name from the database.
    
    Due to ON DELETE CASCADE constraints in the schema, this will also delete:
    - All projects for this company
    - All project_controls for those projects
    - All policies for those projects
    - All evidence_items for those projects
    - All analysis_runs for those projects
    
    Returns:
        Number of rows deleted (should be 1 if company exists, 0 if not found)
    """
    query = """
        DELETE FROM companies WHERE name = %s
    """
    return db.execute_update(query, (company_name,))

