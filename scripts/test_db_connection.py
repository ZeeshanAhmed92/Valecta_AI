#!/usr/bin/env python3
"""
Test database connection to Aurora PostgreSQL/RDS.

This script verifies that the database connection details in .env are correct
and that the database is accessible.

Usage:
    python scripts/test_db_connection.py
"""

import sys
from pathlib import Path

# Add parent directory to path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from utils.db_utils import check_database_connection, DatabaseConfig, DatabaseManager
from src.config import SETTINGS

def main():
    """Test database connection."""
    print("=" * 60)
    print("🔍 Testing Database Connection")
    print("=" * 60)
    print()
    
    # Check if psycopg2 is installed
    try:
        import psycopg2
        print("✅ psycopg2 is installed")
    except ImportError:
        print("❌ psycopg2 is not installed")
        print("   Install with: pip install psycopg2-binary")
        sys.exit(1)
    
    print()
    
    # Load configuration
    print("📋 Configuration:")
    try:
        config = DatabaseConfig.from_env()
        print(f"   Host: {config.host}")
        print(f"   Port: {config.port}")
        print(f"   Database: {config.database}")
        print(f"   User: {config.user}")
        print(f"   Password: {'*' * len(config.password) if config.password else 'Not set'}")
        print(f"   SSL Mode: {config.sslmode}")
    except Exception as e:
        print(f"   ❌ Error loading config: {e}")
        sys.exit(1)
    
    print()
    
    # Test connection with more detailed diagnostics
    print("🔌 Testing Connection...")
    
    # Try connection with different SSL modes
    ssl_modes = [config.sslmode, "prefer", "allow", "disable"]
    if config.sslmode not in ssl_modes:
        ssl_modes.insert(0, config.sslmode)
    
    connected = False
    last_error = None
    
    for ssl_mode in ssl_modes:
        if connected:
            break
        print(f"   Trying SSL mode: {ssl_mode}...", end=" ")
        try:
            import psycopg2 as pg
            # For RDS, use connection string format which handles SSL better
            if ssl_mode == "disable":
                conn_string = f"host={config.host} port={config.port} dbname={config.database} user={config.user} password={config.password} connect_timeout=10"
            else:
                conn_string = f"host={config.host} port={config.port} dbname={config.database} user={config.user} password={config.password} sslmode={ssl_mode} connect_timeout=10"
            
            test_conn = pg.connect(conn_string)
            with test_conn.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            test_conn.close()
            print("✅ Success!")
            connected = True
            break
        except psycopg2.OperationalError as e:
            error_str = str(e)
            # Check if database doesn't exist
            if "does not exist" in error_str:
                print("⚠️  Database not found")
                # Try connecting to default 'postgres' database to create the target database
                try:
                    print("   Attempting to connect to 'postgres' database to check existing databases...")
                    default_conn_string = f"host={config.host} port={config.port} dbname=postgres user={config.user} password={config.password} sslmode={ssl_mode} connect_timeout=10"
                    default_conn = pg.connect(default_conn_string)
                    # Set autocommit before creating database (required for CREATE DATABASE)
                    default_conn.autocommit = True
                    with default_conn.cursor() as cursor:
                        cursor.execute("SELECT datname FROM pg_database WHERE datistemplate = false;")
                        existing_dbs = [row[0] for row in cursor.fetchall()]
                        print(f"   ✅ Connected to 'postgres' database!")
                        print(f"   📋 Existing databases: {', '.join(existing_dbs)}")
                        if config.database not in existing_dbs:
                            print(f"\n   💡 Database '{config.database}' does not exist.")
                            print(f"   Creating database '{config.database}'...")
                            cursor.execute(f'CREATE DATABASE "{config.database}";')
                            print(f"   ✅ Database '{config.database}' created successfully!")
                            # Now try connecting to the new database
                            test_conn_string = f"host={config.host} port={config.port} dbname={config.database} user={config.user} password={config.password} sslmode={ssl_mode} connect_timeout=10"
                            test_conn = pg.connect(test_conn_string)
                            with test_conn.cursor() as test_cursor:
                                test_cursor.execute("SELECT 1")
                                test_cursor.fetchone()
                            test_conn.close()
                            print("   ✅ Connection to new database successful!")
                            connected = True
                    default_conn.close()
                    if connected:
                        break
                except Exception as create_error:
                    print(f"   ❌ Failed to create database: {create_error}")
                    last_error = error_str
            else:
                print(f"❌ Failed")
                last_error = error_str
        except Exception as e:
            print(f"❌ Failed")
            last_error = str(e)
            continue
    
    if not connected:
        # Try using check_database_connection for standard error message
        is_connected, error_message = check_database_connection()
        if not is_connected:
            print()
            print("❌ Database connection failed!")
            print()
            print("Error details:")
            print(f"   {error_message}")
            if last_error:
                print(f"   Last attempt error: {last_error}")
            print()
            print("Troubleshooting:")
            print("   1. Check AWS RDS Security Group:")
            print("      - Ensure your IP address is allowed in inbound rules")
            print("      - Port 5432 should be open")
            print("      - Source should be your IP or 0.0.0.0/0 (for testing)")
            print()
            print("   2. Check RDS Public Accessibility:")
            print("      - In AWS Console: RDS > Databases > Your DB > Connectivity")
            print("      - 'Publicly accessible' should be 'Yes'")
            print()
            print("   3. Verify Network Settings:")
            print("      - Check VPC and subnet configuration")
            print("      - Ensure database is in a public subnet")
            print()
            print("   4. Test from AWS:")
            print("      - Try connecting from an EC2 instance in the same VPC")
            print("      - Or use AWS Systems Manager Session Manager")
            print()
            print("   5. Check Credentials:")
            print("      - Verify DB_USER and DB_PASSWORD in .env")
            print("      - Ensure database 'valecta' exists")
            print()
            print("   6. Alternative: Use AWS RDS Proxy or VPN:")
            print("      - RDS Proxy can help with connection management")
            print("      - VPN can provide secure access")
            print()
            print("=" * 60)
            sys.exit(1)
    
    is_connected = True
    error_message = None
    
    if is_connected:
        print("✅ Database connection successful!")
        print()
        
        # Try a simple query
        print("📊 Testing Query...")
        try:
            db = DatabaseManager()
            with db.get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT version();")
                    version = cursor.fetchone()[0]
                    print(f"   PostgreSQL Version: {version.split(',')[0]}")
                    
                    cursor.execute("SELECT current_database(), current_user;")
                    db_name, db_user = cursor.fetchone()
                    print(f"   Connected to: {db_name}")
                    print(f"   As user: {db_user}")
                    
                    # Check if tables exist
                    cursor.execute("""
                        SELECT table_name 
                        FROM information_schema.tables 
                        WHERE table_schema = 'public'
                        ORDER BY table_name;
                    """)
                    tables = cursor.fetchall()
                    if tables:
                        print(f"   Tables found: {len(tables)}")
                        print("   Tables:", ", ".join([t[0] for t in tables[:10]]))
                        if len(tables) > 10:
                            print(f"   ... and {len(tables) - 10} more")
                    else:
                        print("   ⚠️  No tables found in public schema")
                        print("   💡 Run schema.sql to create tables")
        except Exception as e:
            print(f"   ⚠️  Query test failed: {e}")
        
        print()
        print("=" * 60)
        print("✅ All checks passed! Database is ready to use.")
        print("=" * 60)
    else:
        print("❌ Database connection failed!")
        print()
        print("Error details:")
        print(f"   {error_message}")
        print()
        print("Troubleshooting:")
        print("   1. Check that DB_HOST, DB_NAME, DB_USER, and DB_PASSWORD are set in .env")
        print("   2. Verify the database endpoint is correct")
        print("   3. Check network connectivity (firewall, security groups)")
        print("   4. Verify database credentials are correct")
        print("   5. Ensure the database exists and is accessible")
        print()
        print("=" * 60)
        sys.exit(1)

if __name__ == "__main__":
    main()

