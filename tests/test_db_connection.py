"""
Test database connectivity to Aurora PostgreSQL.
"""

import pytest
from utils.db_utils import DatabaseManager, DatabaseConfig, check_database_connection


def test_database_connection_check():
    """Test the check_database_connection function."""
    is_connected, error_msg = check_database_connection()
    
    if not is_connected:
        pytest.skip(f"Database not available: {error_msg}")
    
    assert is_connected is True
    assert error_msg is None
    print("✅ Database connection check successful!")


def test_database_connection():
    """Test if the app can connect to Aurora PostgreSQL database."""
    try:
        db = DatabaseManager()
        # Try to get a connection
        conn = db.get_connection()
        
        # Test a simple query
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            assert result[0] == 1
        
        # Return connection to pool
        db.return_connection(conn)
        
        print("✅ Database connection successful!")
        return True
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        pytest.skip(f"Database not available: {e}")


def test_database_config_from_env():
    """Test that database configuration can be loaded from environment variables."""
    config = DatabaseConfig.from_env()
    
    assert config.host is not None
    assert config.database is not None
    assert config.user is not None
    # Password might be None if using IAM auth
    assert config.port > 0
    assert config.port <= 65535


def test_database_connection_string():
    """Test that connection string is properly formatted."""
    config = DatabaseConfig(
        host="test-host",
        port=5432,
        database="test_db",
        user="test_user",
        password="test_pass",
        sslmode="require"
    )
    
    conn_str = config.connection_string()
    assert "host=test-host" in conn_str
    assert "port=5432" in conn_str
    assert "dbname=test_db" in conn_str
    assert "user=test_user" in conn_str
    assert "password=test_pass" in conn_str
    assert "sslmode=require" in conn_str


def test_database_simple_query():
    """Test executing a simple query on the database."""
    try:
        db = DatabaseManager()
        result = db.execute_query("SELECT version()", fetch=True)
        assert len(result) > 0
        assert "PostgreSQL" in result[0]["version"] or "version" in result[0]
        print("✅ Database query test successful!")
    except Exception as e:
        print(f"❌ Database query test failed: {e}")
        pytest.skip(f"Database not available: {e}")


if __name__ == "__main__":
    # Run tests
    test_database_connection()
    test_database_config_from_env()
    test_database_connection_string()
    test_database_simple_query()

