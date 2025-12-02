# Database Setup Guide

This guide explains how to set up and use the PostgreSQL database for Valecta AI Auditor with Amazon Aurora.

## Prerequisites

- Amazon Aurora PostgreSQL cluster (or local PostgreSQL instance)
- Python package: `psycopg2-binary`
- Environment variables configured (see below)

## Environment Variables

Add these to your `.env` file:

```env
# Database Configuration
DB_HOST=your-aurora-cluster-endpoint.region.rds.amazonaws.com
DB_PORT=5432
DB_NAME=valecta
DB_USER=postgres
DB_PASSWORD=your-secure-password
DB_SSLMODE=require
DB_POOL_MIN=1
DB_POOL_MAX=10
```

## Setup Steps

### 1. Create Database

Connect to your Aurora PostgreSQL instance and create the database:

```sql
CREATE DATABASE valecta;
```

### 2. Run Schema

Execute the schema file to create all tables, views, and functions:

```bash
psql -h your-aurora-endpoint -U postgres -d valecta -f schema.sql
```

Or using Python:

```python
from utils.db_utils import DatabaseManager
import psycopg2

# Read and execute schema
with open('schema.sql', 'r') as f:
    schema_sql = f.read()

db = DatabaseManager()
conn = db.get_connection()
try:
    with conn.cursor() as cursor:
        cursor.execute(schema_sql)
        conn.commit()
finally:
    db.return_connection(conn)
```

### 3. Populate ISO 27001 Controls

Run the script to populate all ISO 27001:2022 Annex A controls:

```bash
python scripts/populate_iso_controls.py
```

This reads from `data/ISO_27001_2022_Controls_List.json` and inserts all 93 controls.

## Database Schema Overview

### Core Tables

- **companies**: Organizations using the system
- **projects**: ISO 27001 audit projects for each company
- **annex_controls**: Static list of ISO 27001:2022 Annex A controls (93 controls)
- **project_controls**: Assessment results for each control in each project
- **policies**: Policy documents uploaded, optionally linked to controls
- **evidence_items**: Evidence files uploaded to support control compliance
- **analysis_runs**: Tracks each analysis execution for audit trail

### Views

- **project_summary**: Aggregated statistics for dashboard display
  - Total controls, compliant/non-compliant counts
  - Risk level breakdowns
  - Policy and evidence counts
  - Compliance percentage

- **control_assessment_summary**: Detailed control assessment with policy and evidence counts

## Usage Examples

### Get Project Summary for Dashboard

```python
from utils.db_utils import DatabaseManager, get_project_summary

db = DatabaseManager()
summary = get_project_summary(db, project_id="your-project-uuid")

print(f"Compliance: {summary['compliance_percentage']}%")
print(f"Total Controls: {summary['total_controls']}")
print(f"Compliant: {summary['compliant_controls']}")
print(f"Non-Compliant: {summary['non_compliant_controls']}")
```

### Create a Project

```python
from utils.db_utils import DatabaseManager, create_project

db = DatabaseManager()
project_id = create_project(
    db,
    company_id="company-uuid",
    name="Q1 2024 ISO 27001 Audit",
    description="First quarter compliance audit",
    created_by="user@example.com"
)
```

### Update Control Assessment

```python
from utils.db_utils import DatabaseManager, update_project_control

db = DatabaseManager()
update_project_control(
    db,
    project_id="project-uuid",
    annex_control_id="control-uuid",
    status="compliant",
    risk_level="low",
    risk_score=20,
    implementation_status="fully_implemented",
    notes="Policy A.5.1 is in place and reviewed quarterly",
    reviewed_by="auditor@example.com"
)
```

### Create Policy Record

```python
from utils.db_utils import DatabaseManager, create_policy

db = DatabaseManager()
policy_id = create_policy(
    db,
    project_id="project-uuid",
    name="Information Security Policy.pdf",
    s3_key="project-name/policy/information_security_policy.pdf",
    file_type="pdf",
    file_size=102400,
    annex_control_id="control-uuid",  # Optional: link to specific control
    ai_detected=True,
    ai_confidence=0.95,
    uploaded_by="user@example.com"
)
```

### Create Evidence Item

```python
from utils.db_utils import DatabaseManager, create_evidence_item

db = DatabaseManager()
evidence_id = create_evidence_item(
    db,
    project_id="project-uuid",
    annex_control_id="control-uuid",
    name="Access Control Screenshot.png",
    s3_key="project-name/evidence/access_control_screenshot.png",
    file_type="png",
    file_size=51200,
    ai_confidence=0.88,
    ai_description="Screenshot showing access control configuration",
    uploaded_by="user@example.com"
)
```

## Dashboard Integration

The `project_summary` view provides all the data needed for the dashboard:

```python
from utils.db_utils import DatabaseManager, get_all_project_summaries

db = DatabaseManager()
summaries = get_all_project_summaries(db)

for project in summaries:
    print(f"{project['project_name']}:")
    print(f"  Compliance: {project['compliance_percentage']}%")
    print(f"  Findings: {project['non_compliant_controls']} non-compliant, "
          f"{project['partially_compliant_controls']} partially compliant")
    print(f"  Risks: {project['critical_risks']} critical, "
          f"{project['high_risks']} high")
```

## Security Considerations

1. **Use SSL**: Always set `DB_SSLMODE=require` for Aurora connections
2. **Connection Pooling**: The `DatabaseManager` uses connection pooling to manage resources
3. **Parameterized Queries**: All queries use parameterized statements to prevent SQL injection
4. **Least Privilege**: Create a dedicated database user with only necessary permissions

## Backup and Maintenance

### Backup

```bash
pg_dump -h your-aurora-endpoint -U postgres -d valecta -F c -f backup.dump
```

### Restore

```bash
pg_restore -h your-aurora-endpoint -U postgres -d valecta backup.dump
```

## Troubleshooting

### Connection Issues

- Verify Aurora endpoint is correct
- Check security group allows connections from your IP
- Ensure SSL mode matches Aurora requirements
- Verify credentials are correct

### Performance

- Monitor connection pool usage
- Add indexes for frequently queried columns
- Use the `project_summary` view instead of aggregating in application code
- Consider read replicas for reporting queries

## Next Steps

1. Integrate database operations into `app.py`
2. Update dashboard to use `project_summary` view
3. Store analysis results in `project_controls` table
4. Link uploaded files to `policies` and `evidence_items` tables
5. Track analysis runs in `analysis_runs` table

