# Report Versioning System

## Overview

The Valecta AI Auditor implements semantic versioning (following GitHub standards) for analysis reports. Each analysis run for a project creates a new versioned report stored in S3.

## Version Format

Versions follow semantic versioning: `major.minor.patch`

- **First analysis**: `0.0.0`
- **Second analysis**: `0.0.1` (patch increment)
- **Minor changes**: `0.1.0` (minor increment)
- **Major changes**: `1.0.0` (major increment)

## S3 Storage Structure

Reports are stored in S3 with the following structure:

```
{project}/
  reports/
    v0.0.0/
      analysis.xlsx
      summary.pdf
      summary.html
    v0.0.1/
      analysis.xlsx
      summary.pdf
      summary.html
    v0.1.0/
      analysis.xlsx
      summary.pdf
      summary.html
```

## How It Works

### 1. Version Creation

When you run an analysis:
1. The system checks existing versions for the project in S3
2. Automatically increments the patch version (e.g., `0.0.0` → `0.0.1`)
3. Creates a new versioned directory in S3
4. Stores all report files in that directory

### 2. Version Tracking

- Versions are tracked in the `analysis_runs` table in the database
- Each analysis run has a unique `(project_id, version)` combination
- Versions are sorted and displayed with the latest first

### 3. Report Access

In Step 5 (Download Results):
- A version selector dropdown shows all available versions
- The latest version is selected by default
- Each version's files can be downloaded independently
- Files are organized by version in S3

## Database Schema

The `analysis_runs` table includes:

```sql
CREATE TABLE analysis_runs (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL,
    version VARCHAR(20) NOT NULL,  -- e.g., "0.0.0", "1.2.3"
    status VARCHAR(50),
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    model_used VARCHAR(100),
    ...
    UNIQUE(project_id, version)
);
```

## API Functions

### Version Utilities (`utils/version_utils.py`)

- `parse_version(version_str)`: Parse version string to tuple
- `format_version(major, minor, patch)`: Format tuple to version string
- `get_next_version(existing_versions, version_type)`: Get next version
- `compare_versions(version1, version2)`: Compare two versions

### S3 Utilities (`utils/s3_utils.py`)

- `upload_report_file(project, version, local_path, filename)`: Upload report to versioned S3 path
- `list_report_versions(project)`: List all versions for a project
- `list_report_files(project, version)`: List files for a specific version

### Database Utilities (`utils/db_utils.py`)

- `create_analysis_run(project_id, version, ...)`: Create analysis run with version
- `get_project_versions(project_id)`: Get all versions for a project
- `get_latest_version(project_id)`: Get the latest version

## Usage Examples

### Running an Analysis

```python
# The system automatically:
# 1. Gets existing versions: ["0.0.0", "0.0.1"]
# 2. Creates next version: "0.0.2"
# 3. Stores reports in: {project}/reports/v0.0.2/
```

### Accessing Reports

```python
from utils.s3_utils import list_report_versions, list_report_files

# List all versions
versions = list_report_versions("my-project")
# Returns: ["0.0.2", "0.0.1", "0.0.0"]  # Latest first

# Get files for a version
files = list_report_files("my-project", "0.0.2")
# Returns: [S3File(...), S3File(...), ...]
```

## Dashboard Integration

The project dashboard shows:
- **Latest version** in the status badge (e.g., "✅ v0.0.2")
- **Version count** in project statistics
- **Version selector** in Step 5 for downloading specific versions

## Benefits

1. **Version History**: Keep all previous analysis results
2. **Comparison**: Compare results across versions
3. **Rollback**: Access previous versions if needed
4. **Audit Trail**: Track analysis evolution over time
5. **Organized Storage**: Clean S3 structure per project and version

## Future Enhancements

- Version comparison view
- Version diff functionality
- Automatic version tagging (major/minor/patch based on changes)
- Version notes/descriptions
- Version archiving for old reports

