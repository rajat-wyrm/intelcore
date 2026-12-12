"""
IntelCore Storage - Production PostgreSQL + pgvector Schema.
Implements the 15-table Sales Operating System schema specified in Section 13.
Includes vector embeddings (pgvector) for semantic institutional matching.
"""

POSTGRES_SCHEMA_SQL = """
-- Enable pgvector extension for semantic similarity search
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Institutions
CREATE TABLE IF NOT EXISTS institutions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id VARCHAR(100) UNIQUE NOT NULL,
    official_name VARCHAR(255) NOT NULL,
    alternative_names JSONB DEFAULT '[]',
    institution_type VARCHAR(100) NOT NULL,
    ownership_type VARCHAR(100),
    recognition_status VARCHAR(100),
    aicte_id VARCHAR(50),
    aishe_id VARCHAR(50),
    ugc_id VARCHAR(50),
    university_affiliation VARCHAR(255),
    official_website VARCHAR(500),
    official_domain VARCHAR(255),
    country VARCHAR(100) DEFAULT 'India',
    state VARCHAR(100) NOT NULL,
    district VARCHAR(100) NOT NULL,
    city VARCHAR(100) NOT NULL,
    complete_address TEXT NOT NULL,
    pincode VARCHAR(20),
    latitude NUMERIC(10, 6),
    longitude NUMERIC(10, 6),
    embedding vector(384), -- Semantic vector for name & description
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Institution Campuses
CREATE TABLE IF NOT EXISTS institution_campuses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id UUID REFERENCES institutions(id) ON DELETE CASCADE,
    campus_name VARCHAR(255) NOT NULL,
    city VARCHAR(100) NOT NULL,
    is_main_campus BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Institution Departments
CREATE TABLE IF NOT EXISTS institution_departments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id UUID REFERENCES institutions(id) ON DELETE CASCADE,
    department_name VARCHAR(255) NOT NULL,
    hod_name VARCHAR(255),
    hod_email VARCHAR(255),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Institution Contacts (Decision-Makers)
CREATE TABLE IF NOT EXISTS institution_contacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contact_id VARCHAR(100) UNIQUE NOT NULL,
    institution_id UUID REFERENCES institutions(id) ON DELETE CASCADE,
    full_name VARCHAR(255) NOT NULL,
    designation VARCHAR(255) NOT NULL,
    department VARCHAR(255),
    seniority_level VARCHAR(50) NOT NULL, -- LEVEL_A_TPO, LEVEL_B_LEADERSHIP, LEVEL_C_INNOVATION
    confidence_score INTEGER DEFAULT 0, -- 0 to 100 Quality Score
    confidence_classification VARCHAR(50) DEFAULT 'UNCONFIRMED',
    current_status VARCHAR(50) DEFAULT 'ACTIVE',
    outreach_eligibility VARCHAR(50) DEFAULT 'PENDING',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 5. Contact Channels (Distinct Personal Emails, Mobiles, LinkedIn)
CREATE TABLE IF NOT EXISTS contact_channels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contact_id UUID REFERENCES institution_contacts(id) ON DELETE CASCADE,
    channel_type VARCHAR(50) NOT NULL, -- 'EMAIL', 'MOBILE', 'LINKEDIN', 'PHONE'
    channel_value VARCHAR(500) NOT NULL,
    is_primary BOOLEAN DEFAULT FALSE,
    verification_status VARCHAR(50) DEFAULT 'PENDING',
    reacher_verdict VARCHAR(50), -- 'DELIVERABLE', 'RISKY', 'UNDELIVERABLE'
    dot_compliant BOOLEAN DEFAULT FALSE,
    last_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 6. Institution Placements
CREATE TABLE IF NOT EXISTS institution_placements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id UUID REFERENCES institutions(id) ON DELETE CASCADE,
    academic_year VARCHAR(20) NOT NULL,
    total_students_placed INTEGER,
    highest_ctc_lpa NUMERIC(8, 2),
    average_ctc_lpa NUMERIC(8, 2),
    top_recruiters JSONB DEFAULT '[]',
    placement_report_url VARCHAR(500),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 7. Institution Accreditations
CREATE TABLE IF NOT EXISTS institution_accreditations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id UUID REFERENCES institutions(id) ON DELETE CASCADE,
    accreditation_body VARCHAR(50) NOT NULL, -- 'NAAC', 'NBA', 'NIRF', 'AICTE'
    score_or_grade VARCHAR(50),
    valid_until DATE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 8. Institution Sources (Evidence & Provenance)
CREATE TABLE IF NOT EXISTS institution_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_id UUID NOT NULL,
    entity_type VARCHAR(50) NOT NULL,
    source_url VARCHAR(1000) NOT NULL,
    evidence_excerpt TEXT NOT NULL,
    source_authority VARCHAR(100) NOT NULL,
    extracted_at TIMESTAMPTZ DEFAULT NOW()
);

-- 9. Crawl Jobs
CREATE TABLE IF NOT EXISTS crawl_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_domain VARCHAR(255) NOT NULL,
    crawler_name VARCHAR(100) NOT NULL,
    status VARCHAR(50) NOT NULL,
    pages_crawled INTEGER DEFAULT 0,
    started_at TIMESTAMPTZ DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

-- 10. Crawl Pages
CREATE TABLE IF NOT EXISTS crawl_pages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID REFERENCES crawl_jobs(id) ON DELETE CASCADE,
    url VARCHAR(1000) NOT NULL,
    http_status INTEGER,
    title VARCHAR(500),
    page_text TEXT,
    markdown_content TEXT,
    fetched_at TIMESTAMPTZ DEFAULT NOW()
);

-- 11. Contact Verifications (Audit Log)
CREATE TABLE IF NOT EXISTS contact_verifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contact_id UUID REFERENCES institution_contacts(id) ON DELETE CASCADE,
    verification_method VARCHAR(100) NOT NULL,
    provider VARCHAR(100) NOT NULL,
    status VARCHAR(50) NOT NULL,
    evidence_url VARCHAR(1000),
    evidence_excerpt TEXT,
    checked_at TIMESTAMPTZ DEFAULT NOW()
);

-- 12. Entity Matches (Deduplication & Linkage)
CREATE TABLE IF NOT EXISTS entity_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_entity_id UUID NOT NULL,
    target_entity_id UUID NOT NULL,
    match_probability NUMERIC(5, 4) NOT NULL,
    match_method VARCHAR(50) NOT NULL,
    status VARCHAR(50) DEFAULT 'LINKED'
);

-- 13. Institution Events (Hackathons, Summits, Competitions)
CREATE TABLE IF NOT EXISTS institution_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id UUID REFERENCES institutions(id) ON DELETE CASCADE,
    event_name VARCHAR(255) NOT NULL,
    event_type VARCHAR(50) NOT NULL, -- 'HACKATHON', 'WORKSHOP', 'TECH_FEST'
    organizer_contact VARCHAR(255),
    event_date DATE,
    sponsor_brands JSONB DEFAULT '[]',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
"""

class PostgresSchemaManager:
    @staticmethod
    def get_ddl_script() -> str:
        return POSTGRES_SCHEMA_SQL
