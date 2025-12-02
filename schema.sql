-- PostgreSQL Schema for Valecta AI Auditor
-- Designed for Amazon Aurora PostgreSQL
-- Tracks companies, projects, ISO 27001 controls, policies, and evidence

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- COMPANIES TABLE
-- ============================================================================
CREATE TABLE companies (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    created_by VARCHAR(255),
    is_active BOOLEAN DEFAULT TRUE
);

CREATE INDEX idx_companies_name ON companies(name);
CREATE INDEX idx_companies_active ON companies(is_active);

-- ============================================================================
-- PROJECTS TABLE
-- ============================================================================
CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    company_id UUID NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    status VARCHAR(50) DEFAULT 'active', -- active, completed, archived
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    last_analyzed_at TIMESTAMP WITH TIME ZONE,
    created_by VARCHAR(255),
    UNIQUE(company_id, name)
);

CREATE INDEX idx_projects_company_id ON projects(company_id);
CREATE INDEX idx_projects_status ON projects(status);
CREATE INDEX idx_projects_name ON projects(name);

-- ============================================================================
-- ANNEX CONTROLS TABLE (Static ISO 27001:2022 Controls)
-- ============================================================================
CREATE TABLE annex_controls (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(20) NOT NULL UNIQUE, -- e.g., "A.5.1", "A.7.2"
    title VARCHAR(500) NOT NULL,
    description TEXT,
    clause VARCHAR(50), -- e.g., "A.5", "A.7"
    control_type VARCHAR(50), -- preventive, detective, corrective
    domain VARCHAR(100), -- Information security policies, Organization of information security, etc.
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_annex_controls_code ON annex_controls(code);
CREATE INDEX idx_annex_controls_clause ON annex_controls(clause);
CREATE INDEX idx_annex_controls_domain ON annex_controls(domain);

-- ============================================================================
-- PROJECT CONTROLS TABLE (Assessment Results)
-- ============================================================================
CREATE TABLE project_controls (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    annex_control_id UUID NOT NULL REFERENCES annex_controls(id) ON DELETE CASCADE,
    status VARCHAR(50) NOT NULL DEFAULT 'not_assessed', -- not_assessed, compliant, non_compliant, partially_compliant, not_applicable
    risk_level VARCHAR(50), -- critical, high, medium, low, none
    risk_score INTEGER, -- 0-100
    implementation_status VARCHAR(50), -- not_implemented, partially_implemented, fully_implemented
    notes TEXT,
    last_reviewed_at TIMESTAMP WITH TIME ZONE,
    reviewed_by VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, annex_control_id)
);

CREATE INDEX idx_project_controls_project_id ON project_controls(project_id);
CREATE INDEX idx_project_controls_annex_control_id ON project_controls(annex_control_id);
CREATE INDEX idx_project_controls_status ON project_controls(status);
CREATE INDEX idx_project_controls_risk_level ON project_controls(risk_level);
CREATE INDEX idx_project_controls_implementation_status ON project_controls(implementation_status);

-- ============================================================================
-- POLICIES TABLE
-- ============================================================================
CREATE TABLE policies (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    annex_control_id UUID REFERENCES annex_controls(id) ON DELETE SET NULL,
    name VARCHAR(255) NOT NULL,
    s3_key VARCHAR(500), -- S3 key for the policy file
    url VARCHAR(500), -- Alternative URL if not in S3
    file_type VARCHAR(50), -- pdf, docx, etc.
    file_size BIGINT, -- Size in bytes
    status VARCHAR(50) DEFAULT 'uploaded', -- uploaded, reviewed, approved, rejected
    ai_detected BOOLEAN DEFAULT FALSE, -- Whether AI detected this policy relates to the control
    ai_confidence DECIMAL(5,2), -- 0.00 to 1.00
    uploaded_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    uploaded_by VARCHAR(255),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    reviewed_by VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_policies_project_id ON policies(project_id);
CREATE INDEX idx_policies_annex_control_id ON policies(annex_control_id);
CREATE INDEX idx_policies_status ON policies(status);
CREATE INDEX idx_policies_ai_detected ON policies(ai_detected);

-- ============================================================================
-- EVIDENCE ITEMS TABLE
-- ============================================================================
CREATE TABLE evidence_items (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    annex_control_id UUID NOT NULL REFERENCES annex_controls(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    s3_key VARCHAR(500) NOT NULL, -- S3 key for the evidence file
    file_type VARCHAR(50), -- pdf, docx, png, jpg, etc.
    file_size BIGINT, -- Size in bytes
    ai_confidence DECIMAL(5,2), -- 0.00 to 1.00 - AI confidence that this evidence supports the control
    ai_description TEXT, -- AI-generated description of the evidence
    reviewer_status VARCHAR(50) DEFAULT 'pending', -- pending, approved, rejected, needs_review
    reviewer_notes TEXT,
    uploaded_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    uploaded_by VARCHAR(255),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    reviewed_by VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_evidence_items_project_id ON evidence_items(project_id);
CREATE INDEX idx_evidence_items_annex_control_id ON evidence_items(annex_control_id);
CREATE INDEX idx_evidence_items_reviewer_status ON evidence_items(reviewer_status);
CREATE INDEX idx_evidence_items_ai_confidence ON evidence_items(ai_confidence);

-- ============================================================================
-- ANALYSIS RUNS TABLE (Track each analysis execution)
-- ============================================================================
CREATE TABLE analysis_runs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version VARCHAR(20) NOT NULL, -- Semantic version: 0.0.0, 0.1.0, 1.0.0, etc.
    status VARCHAR(50) NOT NULL DEFAULT 'running', -- running, completed, failed
    started_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP WITH TIME ZONE,
    model_used VARCHAR(100), -- e.g., "openai/gpt-4", "google/gemini-pro"
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_cost DECIMAL(10,4), -- Cost in USD
    error_message TEXT,
    created_by VARCHAR(255),
    UNIQUE(project_id, version)
);

CREATE INDEX idx_analysis_runs_project_id ON analysis_runs(project_id);
CREATE INDEX idx_analysis_runs_status ON analysis_runs(status);
CREATE INDEX idx_analysis_runs_started_at ON analysis_runs(started_at);
CREATE INDEX idx_analysis_runs_version ON analysis_runs(version);
CREATE INDEX idx_analysis_runs_project_version ON analysis_runs(project_id, version);

-- ============================================================================
-- VIEWS FOR DASHBOARD
-- ============================================================================

-- Project Summary View
CREATE OR REPLACE VIEW project_summary AS
SELECT 
    p.id AS project_id,
    p.name AS project_name,
    p.company_id,
    c.name AS company_name,
    p.status AS project_status,
    p.last_analyzed_at,
    COUNT(DISTINCT pc.id) AS total_controls,
    COUNT(DISTINCT CASE WHEN pc.status = 'compliant' THEN pc.id END) AS compliant_controls,
    COUNT(DISTINCT CASE WHEN pc.status = 'non_compliant' THEN pc.id END) AS non_compliant_controls,
    COUNT(DISTINCT CASE WHEN pc.status = 'partially_compliant' THEN pc.id END) AS partially_compliant_controls,
    COUNT(DISTINCT CASE WHEN pc.status = 'not_assessed' THEN pc.id END) AS not_assessed_controls,
    COUNT(DISTINCT CASE WHEN pc.risk_level = 'critical' THEN pc.id END) AS critical_risks,
    COUNT(DISTINCT CASE WHEN pc.risk_level = 'high' THEN pc.id END) AS high_risks,
    COUNT(DISTINCT CASE WHEN pc.risk_level = 'medium' THEN pc.id END) AS medium_risks,
    COUNT(DISTINCT CASE WHEN pc.risk_level = 'low' THEN pc.id END) AS low_risks,
    COUNT(DISTINCT pol.id) AS total_policies,
    COUNT(DISTINCT CASE WHEN pol.ai_detected = TRUE THEN pol.id END) AS ai_detected_policies,
    COUNT(DISTINCT ev.id) AS total_evidence_items,
    COUNT(DISTINCT CASE WHEN ev.reviewer_status = 'approved' THEN ev.id END) AS approved_evidence,
    COUNT(DISTINCT CASE WHEN ev.reviewer_status = 'pending' THEN ev.id END) AS pending_evidence,
    ROUND(
        CASE 
            WHEN COUNT(DISTINCT pc.id) > 0 
            THEN (COUNT(DISTINCT CASE WHEN pc.status = 'compliant' THEN pc.id END)::DECIMAL / COUNT(DISTINCT pc.id)::DECIMAL) * 100
            ELSE 0
        END, 
        2
    ) AS compliance_percentage
FROM projects p
JOIN companies c ON p.company_id = c.id
LEFT JOIN project_controls pc ON p.id = pc.project_id
LEFT JOIN policies pol ON p.id = pol.project_id
LEFT JOIN evidence_items ev ON p.id = ev.project_id
GROUP BY p.id, p.name, p.company_id, c.name, p.status, p.last_analyzed_at;

-- Control Assessment Summary View
CREATE OR REPLACE VIEW control_assessment_summary AS
SELECT 
    pc.id,
    pc.project_id,
    p.name AS project_name,
    pc.annex_control_id,
    ac.code AS control_code,
    ac.title AS control_title,
    pc.status,
    pc.risk_level,
    pc.risk_score,
    pc.implementation_status,
    COUNT(DISTINCT pol.id) AS policy_count,
    COUNT(DISTINCT CASE WHEN pol.ai_detected = TRUE THEN pol.id END) AS ai_detected_policy_count,
    COUNT(DISTINCT ev.id) AS evidence_count,
    COUNT(DISTINCT CASE WHEN ev.reviewer_status = 'approved' THEN ev.id END) AS approved_evidence_count,
    pc.last_reviewed_at,
    pc.updated_at
FROM project_controls pc
JOIN projects p ON pc.project_id = p.id
JOIN annex_controls ac ON pc.annex_control_id = ac.id
LEFT JOIN policies pol ON pc.project_id = pol.project_id AND pc.annex_control_id = pol.annex_control_id
LEFT JOIN evidence_items ev ON pc.project_id = ev.project_id AND pc.annex_control_id = ev.annex_control_id
GROUP BY pc.id, pc.project_id, p.name, pc.annex_control_id, ac.code, ac.title, 
         pc.status, pc.risk_level, pc.risk_score, pc.implementation_status, 
         pc.last_reviewed_at, pc.updated_at;

-- ============================================================================
-- FUNCTIONS
-- ============================================================================

-- Function to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Triggers to auto-update updated_at
CREATE TRIGGER update_companies_updated_at BEFORE UPDATE ON companies
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_projects_updated_at BEFORE UPDATE ON projects
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_annex_controls_updated_at BEFORE UPDATE ON annex_controls
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_project_controls_updated_at BEFORE UPDATE ON project_controls
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_policies_updated_at BEFORE UPDATE ON policies
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_evidence_items_updated_at BEFORE UPDATE ON evidence_items
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- Function to update project's last_analyzed_at when analysis completes
CREATE OR REPLACE FUNCTION update_project_last_analyzed()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status = 'completed' AND OLD.status != 'completed' THEN
        UPDATE projects 
        SET last_analyzed_at = NEW.completed_at 
        WHERE id = NEW.project_id;
    END IF;
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_project_last_analyzed_trigger 
    AFTER UPDATE ON analysis_runs
    FOR EACH ROW 
    WHEN (NEW.status = 'completed' AND OLD.status != 'completed')
    EXECUTE FUNCTION update_project_last_analyzed();

-- ============================================================================
-- INITIAL DATA: ISO 27001:2022 Annex A Controls (Sample - you'll need to add all 93 controls)
-- ============================================================================

-- Note: This is a sample. You'll need to insert all 93 ISO 27001:2022 controls
-- Here are a few examples:

INSERT INTO annex_controls (code, title, description, clause, domain) VALUES
('A.5.1', 'Policies for information security', 'Policies for information security shall be defined, approved by management, published, communicated to and acknowledged by relevant personnel, and reviewed at planned intervals.', 'A.5', 'Information security policies'),
('A.5.2', 'Review of policies for information security', 'Policies for information security shall be reviewed at planned intervals or if significant changes occur.', 'A.5', 'Information security policies'),
('A.7.1', 'Screening', 'Background verification checks on all candidates for employment shall be carried out in accordance with relevant laws, regulations and ethics, and proportional to the business requirements, the classification of the information to be accessed and the perceived risks.', 'A.7', 'Human resource security'),
('A.7.2', 'Terms and conditions of employment', 'The contractual agreements with employees and contractors shall state their and the organization''s responsibilities for information security.', 'A.7', 'Human resource security'),
('A.8.1', 'Inventory of information and other associated assets', 'An inventory of information and other associated assets, including owners, shall be developed and maintained.', 'A.8', 'Asset management')
ON CONFLICT (code) DO NOTHING;

-- ============================================================================
-- COMMENTS
-- ============================================================================

COMMENT ON TABLE companies IS 'Organizations that use the system';
COMMENT ON TABLE projects IS 'ISO 27001 audit projects for each company';
COMMENT ON TABLE annex_controls IS 'Static list of ISO 27001:2022 Annex A controls';
COMMENT ON TABLE project_controls IS 'Assessment results for each control in each project';
COMMENT ON TABLE policies IS 'Policy documents uploaded for projects, optionally linked to controls';
COMMENT ON TABLE evidence_items IS 'Evidence files uploaded to support control compliance';
COMMENT ON TABLE analysis_runs IS 'Tracks each analysis execution for audit trail';

COMMENT ON VIEW project_summary IS 'Aggregated statistics for dashboard display';
COMMENT ON VIEW control_assessment_summary IS 'Detailed control assessment with policy and evidence counts';

