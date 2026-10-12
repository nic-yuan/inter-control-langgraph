-- Supabase (Meoo 托管) 表结构
-- 通过 `meoo db query --file scripts/supabase_schema.sql` 一次性创建。
-- 表位于 Supabase 实例（独立于镜像），重建镜像不会丢失。
-- 注意：evidence_files.file_data 用 TEXT 存储 base64，便于通过 REST(PostgREST) 读写。

CREATE TABLE IF NOT EXISTS specialist_cases (
    id              TEXT PRIMARY KEY,
    company         TEXT NOT NULL,
    business_type   TEXT,
    industry        TEXT,
    effectiveness   TEXT,
    findings_count  INTEGER DEFAULT 0,
    major_count     INTEGER DEFAULT 0,
    important_count INTEGER DEFAULT 0,
    general_count   INTEGER DEFAULT 0,
    case_json       TEXT,
    result_json     TEXT,
    docs_json       TEXT,
    created_at      TEXT,
    updated_at      TEXT
);

CREATE TABLE IF NOT EXISTS evidence_files (
    id           TEXT PRIMARY KEY,
    case_id      TEXT NOT NULL,
    finding_ref  TEXT,
    filename     TEXT NOT NULL,
    file_type    TEXT,
    content_type TEXT,
    file_size    INTEGER DEFAULT 0,
    file_data    TEXT,
    description  TEXT,
    uploaded_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_cases_company ON specialist_cases(company);
CREATE INDEX IF NOT EXISTS idx_cases_created ON specialist_cases(created_at);
CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence_files(case_id);
