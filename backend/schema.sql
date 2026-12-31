-- MIS Platform: foundation schema.
-- Run as the database owner. The app connects as mis_app, which owns nothing and cannot bypass RLS.
-- Tenant isolation: every business table has tenant_id + FORCE ROW LEVEL SECURITY.
-- The app sets the tenant per transaction: SELECT set_config('app.tenant_id', '<uuid>', true).

CREATE TABLE IF NOT EXISTS tenants (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    email         text NOT NULL UNIQUE,  -- global: login happens before the tenant is known
    password_hash text NOT NULL,
    role          text NOT NULL CHECK (role IN ('admin','mis_officer','approver','submitter','viewer')),
    totp_secret   text,                  -- set only after the user confirms a TOTP code
    totp_pending  text,                  -- secret issued by setup, not yet confirmed
    is_active     boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS branches (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    code       text NOT NULL,
    name       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         bigserial PRIMARY KEY,
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    actor_id   uuid,
    action     text NOT NULL,
    target     text,
    details    jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    prev_hash  text NOT NULL,
    hash       text NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_log_tenant_id_idx ON audit_log (tenant_id, id);

-- Row hash, shared by the insert trigger and the verifier so both always agree.
CREATE OR REPLACE FUNCTION audit_row_hash(a audit_log) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT encode(sha256(convert_to(concat_ws('|',
        a.prev_hash, a.tenant_id, a.actor_id, a.action, a.target, a.details::text,
        to_char(a.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US')), 'UTF8')), 'hex')
$$;

-- Per-tenant hash chain; the advisory lock serialises concurrent inserts of one tenant.
CREATE OR REPLACE FUNCTION audit_chain() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text, 0));
    NEW.created_at := clock_timestamp();
    SELECT hash INTO NEW.prev_hash FROM audit_log
     WHERE tenant_id = NEW.tenant_id ORDER BY id DESC LIMIT 1;
    NEW.prev_hash := coalesce(NEW.prev_hash, 'genesis');
    NEW.hash := audit_row_hash(NEW);
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS audit_chain ON audit_log;
CREATE TRIGGER audit_chain BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_chain();

-- ---------- submission portal ----------
-- Submitters belong to one branch; everyone else sees all branches of their tenant.
ALTER TABLE users ADD COLUMN IF NOT EXISTS branch_id uuid REFERENCES branches(id);
-- Secret part of the branch's email-in address (inbox+<token>@domain).
ALTER TABLE branches ADD COLUMN IF NOT EXISTS intake_token text NOT NULL UNIQUE
    DEFAULT replace(gen_random_uuid()::text, '-', '');

-- What every branch must send each day, and by when (local time of the report type's zone).
CREATE TABLE IF NOT EXISTS report_types (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    code       text NOT NULL CHECK (code ~ '^[a-z0-9_]{1,40}$'),
    name       text NOT NULL,
    cutoff     time NOT NULL,
    timezone   text NOT NULL DEFAULT 'Asia/Dhaka',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code)
);

-- Every received file, stored unchanged (by sha256). A later submission for the same
-- branch/report/date replaces the earlier one on the status board; nothing is deleted.
CREATE TABLE IF NOT EXISTS submissions (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    branch_id      uuid NOT NULL REFERENCES branches(id),
    report_type_id uuid NOT NULL REFERENCES report_types(id),
    business_date  date NOT NULL,
    original_name  text NOT NULL,
    file_kind      text NOT NULL CHECK (file_kind IN ('xlsx','xls','csv')),
    sha256         text NOT NULL,
    size_bytes     integer NOT NULL,
    channel        text NOT NULL CHECK (channel IN ('web','email')),
    submitted_by   uuid REFERENCES users(id),
    received_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS submissions_lookup_idx
    ON submissions (tenant_id, report_type_id, business_date, branch_id, received_at DESC);

-- ---------- mapping and validation ----------
-- Standard fields each report type is converted into, e.g.
-- [{"name":"sku","type":"text","required":true}, {"name":"qty","type":"number","min":0}]
ALTER TABLE report_types ADD COLUMN IF NOT EXISTS fields jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE report_types ADD COLUMN IF NOT EXISTS key_fields text[] NOT NULL DEFAULT '{}';

-- How one branch's file layout maps to the standard fields. Versions are never edited.
CREATE TABLE IF NOT EXISTS mappings (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    branch_id      uuid NOT NULL REFERENCES branches(id),
    report_type_id uuid NOT NULL REFERENCES report_types(id),
    version        integer NOT NULL,
    sheet          text,                       -- NULL = first sheet
    header_row     integer NOT NULL CHECK (header_row >= 1),
    columns        jsonb NOT NULL,             -- {"sku": "Item Code", "qty": "Quantity"}
    created_by     uuid REFERENCES users(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, branch_id, report_type_id, version)
);

ALTER TABLE submissions ADD COLUMN IF NOT EXISTS processing text NOT NULL DEFAULT 'unprocessed'
    CHECK (processing IN ('unprocessed','needs_mapping','accepted','rejected'));
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS mapping_id uuid REFERENCES mappings(id);
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS issues jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS processed_at timestamptz;

-- Standardised rows of accepted submissions, keeping the source row number for lineage.
CREATE TABLE IF NOT EXISTS submission_rows (
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    submission_id uuid NOT NULL REFERENCES submissions(id),
    source_row    integer NOT NULL,
    data          jsonb NOT NULL,
    PRIMARY KEY (submission_id, source_row)
);

-- ---------- master data ----------
-- Product list. Uploads add or update by code; nothing is deleted (old reports keep their meaning).
CREATE TABLE IF NOT EXISTS skus (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    code       text NOT NULL,              -- as written in the master file
    code_norm  text NOT NULL,              -- upper-case, trimmed: what lookups compare
    name       text NOT NULL,
    category   text,
    unit_price numeric(14,2),
    active     boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, code_norm)
);

-- Monthly sales target per branch (month = first day of the month).
CREATE TABLE IF NOT EXISTS targets (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    branch_id  uuid NOT NULL REFERENCES branches(id),
    month      date NOT NULL CHECK (extract(day FROM month) = 1),
    amount     numeric(16,2) NOT NULL CHECK (amount >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, branch_id, month)
);

-- Cross-field checks per report type, e.g. [{"type":"product","fields":["qty","price"],"equals":"amount"}]
ALTER TABLE skus ADD COLUMN IF NOT EXISTS reorder_level numeric(14,2);  -- stock at or below this is "low"

-- Which branches must send this report (NULL = every branch), e.g. only head office sends the bank export.
ALTER TABLE report_types ADD COLUMN IF NOT EXISTS expected_branches uuid[];

ALTER TABLE report_types ADD COLUMN IF NOT EXISTS rules jsonb NOT NULL DEFAULT '[]'::jsonb;

-- ---------- reports, approval, distribution ----------
-- One generated report file. Never edited: regenerating creates a new run, approval is bound to the file hash.
CREATE TABLE IF NOT EXISTS report_runs (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    template       text NOT NULL CHECK (template IN ('sales_flash')),
    report_type_id uuid NOT NULL REFERENCES report_types(id),
    business_date  date NOT NULL,
    version        integer NOT NULL,
    status         text NOT NULL DEFAULT 'pending_approval'
        CHECK (status IN ('pending_approval','approved','rejected','superseded','distributed')),
    sha256         text NOT NULL,
    summary        jsonb NOT NULL,          -- the numbers in the file, for on-screen review
    inputs         jsonb NOT NULL,          -- lineage: which submissions, files and mapping versions were used
    generated_by   uuid NOT NULL REFERENCES users(id),
    generated_at   timestamptz NOT NULL DEFAULT now(),
    decided_by     uuid REFERENCES users(id),
    decided_at     timestamptz,
    decision_note  text,
    distributed_at timestamptz,
    recipients     text[],
    UNIQUE (tenant_id, report_type_id, business_date, version)
);

ALTER TABLE report_runs ADD COLUMN IF NOT EXISTS pdf_sha256 text;
ALTER TABLE report_runs DROP CONSTRAINT IF EXISTS report_runs_template_check;
ALTER TABLE report_runs ADD CONSTRAINT report_runs_template_check CHECK (template IN ('sales_flash','stock_position','daily_summary','monthly_pack'));  -- NULL when no PDF renderer is configured

-- Who receives a report type's approved reports.
CREATE TABLE IF NOT EXISTS report_recipients (
    tenant_id      uuid NOT NULL REFERENCES tenants(id),
    report_type_id uuid NOT NULL REFERENCES report_types(id),
    email          text NOT NULL,
    PRIMARY KEY (tenant_id, report_type_id, email)
);

-- ---------- reconciliation (Phase 2) ----------
-- What to compare: two report types on the same business date, keyed by branch, compared on an amount.
-- side = {"report_type": "...", "amount_field": "...", "branch_field": null | "field holding the branch code"}
-- (branch_field null = the branch that submitted the file; a field = one file listing many branches, e.g. a bank export)
CREATE TABLE IF NOT EXISTS recon_defs (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    code          text NOT NULL CHECK (code ~ '^[a-z0-9_]{1,40}$'),
    name          text NOT NULL,
    left_side     jsonb NOT NULL,
    right_side    jsonb NOT NULL,
    tolerance_abs numeric(14,2) NOT NULL DEFAULT 0 CHECK (tolerance_abs >= 0),
    tolerance_pct numeric(6,3) NOT NULL DEFAULT 0 CHECK (tolerance_pct >= 0),
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code)
);

-- One reconciliation of one date. Re-running replaces an unsigned run's items; a signed-off run is never changed.
CREATE TABLE IF NOT EXISTS recon_runs (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    def_id        uuid NOT NULL REFERENCES recon_defs(id),
    business_date date NOT NULL,
    version       integer NOT NULL,
    status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open','submitted','signed_off','superseded')),
    summary       jsonb NOT NULL,
    created_by    uuid NOT NULL REFERENCES users(id),
    created_at    timestamptz NOT NULL DEFAULT now(),
    submitted_by  uuid REFERENCES users(id),
    submitted_at  timestamptz,
    signed_by     uuid REFERENCES users(id),
    signed_at     timestamptz,
    UNIQUE (tenant_id, def_id, business_date, version)
);

-- Matches and exceptions. Exceptions need a written explanation before the run can be signed off.
CREATE TABLE IF NOT EXISTS recon_items (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    run_id       uuid NOT NULL REFERENCES recon_runs(id),
    branch_code  text NOT NULL,
    kind         text NOT NULL CHECK (kind IN ('exact','tolerance','group','difference','left_only','right_only')),
    left_amount  numeric(16,2),
    right_amount numeric(16,2),
    difference   numeric(16,2),
    sources      jsonb NOT NULL,           -- lineage: submission ids and source rows on each side
    note         text,
    noted_by     uuid REFERENCES users(id),
    noted_at     timestamptz
);
CREATE INDEX IF NOT EXISTS recon_items_run_idx ON recon_items (run_id);

-- ---------- KPIs and threshold alerts (Phase 2) ----------
-- KPI dictionary. A definition is never edited: a change is a new version, so old alerts keep their meaning.
CREATE TABLE IF NOT EXISTS kpis (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    code        text NOT NULL CHECK (code ~ '^[a-z0-9_]{1,40}$'),
    version     integer NOT NULL,
    name        text NOT NULL,
    description text,
    report_type text NOT NULL,             -- report type code
    field       text,                      -- NULL for count
    agg         text NOT NULL CHECK (agg IN ('sum','count','avg','achievement')),
    unit        text,
    created_by  uuid REFERENCES users(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code, version)
);

CREATE TABLE IF NOT EXISTS kpi_thresholds (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    kpi_code    text NOT NULL,
    op          text NOT NULL CHECK (op IN ('<','<=','>','>=')),
    value       numeric(18,4) NOT NULL,
    scope       text NOT NULL CHECK (scope IN ('branch','total')),
    severity    text NOT NULL DEFAULT 'warn' CHECK (severity IN ('warn','critical')),
    notify      text[] NOT NULL DEFAULT '{}',
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- One alert per threshold, date and branch: checking again never repeats an email.
CREATE TABLE IF NOT EXISTS kpi_alerts (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    threshold_id  uuid NOT NULL REFERENCES kpi_thresholds(id),
    kpi_id        uuid NOT NULL REFERENCES kpis(id),
    business_date date NOT NULL,
    branch_code   text NOT NULL,            -- 'TOTAL' for company-wide thresholds
    value         numeric(18,4) NOT NULL,
    notified      boolean NOT NULL DEFAULT false,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (threshold_id, business_date, branch_code)
);

-- ---------- connectors (Phase 2): machine keys for agents such as the Tally agent ----------
ALTER TABLE submissions DROP CONSTRAINT IF EXISTS submissions_channel_check;
ALTER TABLE submissions ADD CONSTRAINT submissions_channel_check CHECK (channel IN ('web','email','connector','chat'));

-- A key can only send the listed report types for one branch. Only a hash of the secret is stored.
CREATE TABLE IF NOT EXISTS api_keys (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    name         text NOT NULL,
    branch_id    uuid NOT NULL REFERENCES branches(id),
    report_types text[] NOT NULL,
    secret_hash  text NOT NULL,
    created_by   uuid REFERENCES users(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz,
    revoked_at   timestamptz
);

-- ---------- AI (Phase 3) ----------
-- Per-company AI switch. 'off' (default): nothing is ever sent to an AI service.
-- 'aggregates': only column names, KPI names and computed totals may be sent; never rows, names of people or IDs.
CREATE TABLE IF NOT EXISTS tenant_settings (
    tenant_id  uuid PRIMARY KEY REFERENCES tenants(id),
    ai_mode    text NOT NULL DEFAULT 'off' CHECK (ai_mode IN ('off','aggregates')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- 'content': also lets the report reader send a sender's own message or photo (their report) to the AI service.
ALTER TABLE tenant_settings DROP CONSTRAINT IF EXISTS tenant_settings_ai_mode_check;
ALTER TABLE tenant_settings ADD CONSTRAINT tenant_settings_ai_mode_check CHECK (ai_mode IN ('off','aggregates','content'));

-- AI-drafted report summaries. Kept apart from the approved report file, so approval still covers the exact file.
CREATE TABLE IF NOT EXISTS ai_drafts (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    run_id     uuid NOT NULL REFERENCES report_runs(id),
    text       text NOT NULL,
    verified   boolean NOT NULL,          -- every number in the text was found in the report's figures
    model      text,
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Row-level security on every tenant table.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users','branches','audit_log','report_types','submissions','mappings','submission_rows','skus','targets','report_runs','report_recipients','recon_defs','recon_runs','recon_items','kpis','kpi_thresholds','kpi_alerts','api_keys','tenant_settings','ai_drafts'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        -- missing setting -> NULL -> no rows visible, nothing insertable
        EXECUTE format($p$CREATE POLICY tenant_isolation ON %I
            USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)$p$, t);
    END LOOP;
END $$;

-- Last TOTP time step used per user: a code can be used once (no replay within its 90 s window).
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_last_step bigint NOT NULL DEFAULT 0;

-- Failed sign-ins, for throttling. Not tenant data (it exists before anyone is identified), so no RLS.
CREATE TABLE IF NOT EXISTS login_failures (
    id         bigserial PRIMARY KEY,
    email_norm text NOT NULL,
    ip         text NOT NULL,
    at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_failures_at_idx ON login_failures (at);

-- Login lookup runs before a tenant is known; this narrow definer function is the only RLS bypass.
DROP FUNCTION IF EXISTS auth_lookup(text);
CREATE FUNCTION auth_lookup(p_email text)
RETURNS TABLE (id uuid, tenant_id uuid, password_hash text, role text, totp_secret text, totp_last_step bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, password_hash, role, totp_secret, totp_last_step
      FROM users WHERE lower(email) = lower(p_email) AND is_active
$$;

-- Background jobs (reminders) loop over tenants; they get ids only, never names.
CREATE OR REPLACE FUNCTION list_tenant_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$ SELECT id FROM tenants $$;

-- Email-in: the address token picks the branch, and the sender must be an active submitter of it.
CREATE OR REPLACE FUNCTION intake_lookup(p_token text, p_sender text)
RETURNS TABLE (tenant_id uuid, branch_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT b.tenant_id, b.id, u.id
      FROM branches b JOIN users u ON u.branch_id = b.id AND u.tenant_id = b.tenant_id
     WHERE b.intake_token = p_token AND lower(u.email) = lower(p_sender)
       AND u.is_active AND u.role = 'submitter'
$$;

-- Connector login: find a key by id before the tenant is known (the secret is checked by the app).
CREATE OR REPLACE FUNCTION api_key_lookup(p_id uuid)
RETURNS TABLE (id uuid, tenant_id uuid, branch_id uuid, report_types text[], secret_hash text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, branch_id, report_types, secret_hash FROM api_keys WHERE id = p_id AND revoked_at IS NULL
$$;

-- Read-only data feed keys (Power BI, Excel Power Query): a key reads only the report types it lists.
CREATE TABLE IF NOT EXISTS feed_keys (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    name         text NOT NULL,
    report_types text[] NOT NULL,
    secret_hash  text NOT NULL,
    created_by   uuid REFERENCES users(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz,
    revoked_at   timestamptz
);
ALTER TABLE feed_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE feed_keys FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON feed_keys;
CREATE POLICY tenant_isolation ON feed_keys
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

CREATE OR REPLACE FUNCTION feed_key_lookup(p_id uuid)
RETURNS TABLE (id uuid, tenant_id uuid, report_types text[], secret_hash text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, report_types, secret_hash FROM feed_keys WHERE id = p_id AND revoked_at IS NULL
$$;

-- Ratio KPIs (e.g. present / on roll): sum(field) / sum(denominator) x 100
ALTER TABLE kpis ADD COLUMN IF NOT EXISTS denominator text;

-- Automatic report runs: the scheduler builds the report at run_at (Bangladesh time) for today - day_offset,
-- then it waits for approval like any other run. generated_by is NULL for those (the scheduler is the maker).
ALTER TABLE report_runs ALTER COLUMN generated_by DROP NOT NULL;
CREATE TABLE IF NOT EXISTS report_schedules (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL REFERENCES tenants(id),
    report_type text NOT NULL,
    template    text NOT NULL,
    options     jsonb NOT NULL DEFAULT '{}'::jsonb,   -- amount_field / sku_field / qty_field
    run_at      time NOT NULL,
    day_offset  integer NOT NULL DEFAULT 0 CHECK (day_offset IN (0, 1)),
    active      boolean NOT NULL DEFAULT true,
    created_by  uuid REFERENCES users(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, report_type, template)
);
ALTER TABLE report_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE report_schedules FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON report_schedules;
CREATE POLICY tenant_isolation ON report_schedules
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

-- Area managers: a viewer with branch_scope sees only those branches. Enforced here, not in the API, so every page,
-- total, chart, alert and AI answer is limited the same way. NULL = all branches. Only viewers can be scoped.
ALTER TABLE users ADD COLUMN IF NOT EXISTS branch_scope uuid[];
CREATE OR REPLACE FUNCTION app_branch_scope() RETURNS uuid[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT branch_scope FROM users
     WHERE id = nullif(current_setting('app.user_id', true), '')::uuid
       AND tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid
       AND role = 'viewer'
$$;
DO $$
DECLARE t text;
BEGIN
    -- RESTRICTIVE: applies on top of tenant isolation, never widens it
    EXECUTE 'DROP POLICY IF EXISTS branch_scope ON branches';
    EXECUTE 'CREATE POLICY branch_scope ON branches AS RESTRICTIVE FOR SELECT
             USING ((SELECT app_branch_scope()) IS NULL OR id = ANY((SELECT app_branch_scope())::uuid[]))';
    FOREACH t IN ARRAY ARRAY['submissions','targets'] LOOP
        EXECUTE format('DROP POLICY IF EXISTS branch_scope ON %I', t);
        EXECUTE format('CREATE POLICY branch_scope ON %I AS RESTRICTIVE FOR SELECT
                        USING ((SELECT app_branch_scope()) IS NULL OR branch_id = ANY((SELECT app_branch_scope())::uuid[]))', t);
    END LOOP;
    EXECUTE 'DROP POLICY IF EXISTS branch_scope ON submission_rows';
    EXECUTE 'CREATE POLICY branch_scope ON submission_rows AS RESTRICTIVE FOR SELECT
             USING ((SELECT app_branch_scope()) IS NULL OR submission_id IN (SELECT id FROM submissions))';
    EXECUTE 'DROP POLICY IF EXISTS branch_scope ON kpi_alerts';
    EXECUTE 'CREATE POLICY branch_scope ON kpi_alerts AS RESTRICTIVE FOR SELECT
             USING ((SELECT app_branch_scope()) IS NULL OR branch_code IN (SELECT code FROM branches))';
    -- company-wide numbers: not for a scoped user at all
    FOREACH t IN ARRAY ARRAY['report_runs','recon_runs','recon_items','ai_drafts'] LOOP
        EXECUTE format('DROP POLICY IF EXISTS branch_scope ON %I', t);
        EXECUTE format('CREATE POLICY branch_scope ON %I AS RESTRICTIVE FOR SELECT USING ((SELECT app_branch_scope()) IS NULL)', t);
    END LOOP;
END $$;

-- Raw file retention: uploaded files of finished submissions are deleted after retention_days; the parsed rows,
-- reports and audit trail stay. file_purged_at records when.
ALTER TABLE tenant_settings ADD COLUMN IF NOT EXISTS retention_days integer NOT NULL DEFAULT 90;
ALTER TABLE tenant_settings DROP CONSTRAINT IF EXISTS tenant_settings_retention_check;
ALTER TABLE tenant_settings ADD CONSTRAINT tenant_settings_retention_check CHECK (retention_days BETWEEN 30 AND 3650);
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS file_purged_at timestamptz;

-- A report rebuilt after an earlier version was approved or sent: which run it revises and what changed.
ALTER TABLE report_runs ADD COLUMN IF NOT EXISTS revises uuid REFERENCES report_runs(id);
ALTER TABLE report_runs ADD COLUMN IF NOT EXISTS diff jsonb;

-- A password an admin gave out (new user, import, reset) must be changed at first sign-in.
ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password boolean NOT NULL DEFAULT false;

-- App role: owns nothing, no BYPASSRLS, audit log is insert/select only.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mis_app') THEN
        CREATE ROLE mis_app LOGIN NOBYPASSRLS NOSUPERUSER;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO mis_app;
-- no grant on tenants: the app never lists other companies
GRANT SELECT, INSERT, UPDATE ON users, branches, report_types TO mis_app;
GRANT SELECT, INSERT ON submissions, mappings TO mis_app;
-- the file record itself is immutable; only processing results change
GRANT UPDATE (processing, mapping_id, issues, processed_at, file_purged_at) ON submissions TO mis_app;
GRANT SELECT, INSERT, DELETE ON submission_rows TO mis_app;
GRANT SELECT, INSERT, UPDATE ON skus, targets TO mis_app;
GRANT SELECT, INSERT ON report_runs TO mis_app;
-- the file, numbers and lineage of a run never change; only its workflow columns do
GRANT UPDATE (status, decided_by, decided_at, decision_note, distributed_at, recipients) ON report_runs TO mis_app;
GRANT SELECT, INSERT, DELETE ON report_recipients TO mis_app;
GRANT SELECT, INSERT, UPDATE ON recon_defs TO mis_app;
GRANT SELECT, INSERT ON recon_runs, recon_items TO mis_app;
GRANT UPDATE (status, submitted_by, submitted_at, signed_by, signed_at) ON recon_runs TO mis_app;
GRANT UPDATE (note, noted_by, noted_at) ON recon_items TO mis_app;
GRANT SELECT, INSERT ON kpis, kpi_alerts TO mis_app;
GRANT SELECT, INSERT, UPDATE ON kpi_thresholds TO mis_app;
GRANT SELECT, INSERT ON api_keys TO mis_app;
GRANT UPDATE (last_used_at, revoked_at) ON api_keys TO mis_app;
GRANT SELECT, INSERT, UPDATE ON tenant_settings TO mis_app;
GRANT SELECT, INSERT ON feed_keys TO mis_app;
GRANT SELECT, INSERT, UPDATE ON report_schedules TO mis_app;
GRANT UPDATE (last_used_at, revoked_at) ON feed_keys TO mis_app;
GRANT SELECT, INSERT ON ai_drafts TO mis_app;
GRANT UPDATE (notified) ON kpi_alerts TO mis_app;
GRANT SELECT, INSERT ON audit_log TO mis_app;
GRANT SELECT, INSERT, DELETE ON login_failures TO mis_app;
GRANT USAGE ON SEQUENCE login_failures_id_seq TO mis_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM mis_app;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO mis_app;
REVOKE ALL ON FUNCTION app_branch_scope() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app_branch_scope() TO mis_app;
REVOKE ALL ON FUNCTION feed_key_lookup(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION feed_key_lookup(uuid) TO mis_app;
REVOKE ALL ON FUNCTION auth_lookup(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_lookup(text) TO mis_app;
REVOKE ALL ON FUNCTION list_tenant_ids() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION list_tenant_ids() TO mis_app;
REVOKE ALL ON FUNCTION intake_lookup(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION intake_lookup(text, text) TO mis_app;
REVOKE ALL ON FUNCTION api_key_lookup(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION api_key_lookup(uuid) TO mis_app;

-- Owner's morning summary: who gets it (empty = not sent)
ALTER TABLE tenant_settings ADD COLUMN IF NOT EXISTS summary_to text[] NOT NULL DEFAULT '{}';

-- Line files (POS): distinct count (bills), sum per distinct value (average bill), returned amount (negative lines)
ALTER TABLE kpis DROP CONSTRAINT IF EXISTS kpis_agg_check;
ALTER TABLE kpis ADD CONSTRAINT kpis_agg_check
    CHECK (agg IN ('sum','count','avg','achievement','ratio','per','distinct','per_distinct','returns'));

-- Connector agents: a repeat of the same upload is answered with the first receipt (idempotency key per branch),
-- and each agent reports its runs so admins see its health and get an email when it goes quiet.
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS idem_key text;
CREATE UNIQUE INDEX IF NOT EXISTS submissions_idem ON submissions (tenant_id, branch_id, idem_key) WHERE idem_key IS NOT NULL;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS agent_version text;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS last_run_at timestamptz;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS last_run_ok boolean;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS last_error text;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS last_ok_at timestamptz;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS silent_hours int NOT NULL DEFAULT 26 CHECK (silent_hours BETWEEN 1 AND 720);
GRANT UPDATE (agent_version, last_run_at, last_run_ok, last_error, last_ok_at) ON api_keys TO mis_app;
-- Company keys (no branch): an agent next to a central ERP sends every branch's rows with a `branch` column.
ALTER TABLE api_keys ALTER COLUMN branch_id DROP NOT NULL;

-- Saved paper layouts (an invoice, memo or challan form): a photo of that form is read by the OCR service from the
-- marked boxes, without AI. spec: {"fields": [{name, box, after?, before?}], "table": {...}, "first_row_only": [...]}.
CREATE TABLE IF NOT EXISTS layouts (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES tenants(id),
    name          text NOT NULL,
    report_type   text NOT NULL,
    sample_sha256 text NOT NULL,
    spec          jsonb NOT NULL,
    created_by    uuid REFERENCES users(id),
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, name)
);
ALTER TABLE layouts ENABLE ROW LEVEL SECURITY;
ALTER TABLE layouts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON layouts;
CREATE POLICY tenant_isolation ON layouts
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT, DELETE ON layouts TO mis_app;
GRANT UPDATE (name, spec) ON layouts TO mis_app;

-- Month close: a file for a business date on or before closed_through is taken only from MIS staff (admin,
-- MIS officer), and recorded as an override; branches, agents and email-in are told to ask MIS.
ALTER TABLE tenant_settings ADD COLUMN IF NOT EXISTS closed_through date;
-- Selling-day calendar for target pacing: weekly days off (ISO weekday, 5 = Friday) and dated holidays (Eid ...).
ALTER TABLE tenant_settings ADD COLUMN IF NOT EXISTS weekly_off smallint[] NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS holidays (
    tenant_id uuid NOT NULL REFERENCES tenants(id),
    day       date NOT NULL,
    name      text NOT NULL DEFAULT '',
    PRIMARY KEY (tenant_id, day)
);
ALTER TABLE holidays ENABLE ROW LEVEL SECURITY;
ALTER TABLE holidays FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON holidays;
CREATE POLICY tenant_isolation ON holidays
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT, DELETE ON holidays TO mis_app;

-- WhatsApp reports: a branch user's own WhatsApp number (E.164). One user per number across all companies, so an
-- incoming message finds exactly one sender. Only active submitters report this way (staff sign in with two-step).
ALTER TABLE users ADD COLUMN IF NOT EXISTS whatsapp text UNIQUE;
CREATE OR REPLACE FUNCTION whatsapp_lookup(p_phone text)
RETURNS TABLE (tenant_id uuid, user_id uuid, email text, branch_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT tenant_id, id, email, branch_id FROM users
     WHERE whatsapp = p_phone AND is_active AND role = 'submitter' AND branch_id IS NOT NULL
$$;
REVOKE ALL ON FUNCTION whatsapp_lookup(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION whatsapp_lookup(text) TO mis_app;
-- The draft a sender has been shown on WhatsApp and not yet confirmed ("হ্যাঁ") or dropped ("না"): one per user.
CREATE TABLE IF NOT EXISTS whatsapp_drafts (
    user_id    uuid PRIMARY KEY REFERENCES users(id),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    draft      jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE whatsapp_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_drafts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON whatsapp_drafts;
CREATE POLICY tenant_isolation ON whatsapp_drafts
    USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON whatsapp_drafts TO mis_app;

-- Party (shop) master per branch: the credit limit an order is checked against. name_norm = trimmed, single
-- spaces, case-folded, the same way the order memo's party is compared.
CREATE TABLE IF NOT EXISTS parties (
    tenant_id    uuid NOT NULL REFERENCES tenants(id),
    branch_id    uuid NOT NULL REFERENCES branches(id),
    name         text NOT NULL,
    name_norm    text NOT NULL,
    credit_limit numeric(16,2) CHECK (credit_limit >= 0),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, branch_id, name_norm)
);
-- Monthly sales target per DSR (month = first day of the month), next to the branch target.
CREATE TABLE IF NOT EXISTS dsr_targets (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    branch_id  uuid NOT NULL REFERENCES branches(id),
    month      date NOT NULL CHECK (extract(day FROM month) = 1),
    dsr        text NOT NULL,
    dsr_norm   text NOT NULL,
    amount     numeric(16,2) NOT NULL CHECK (amount >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, branch_id, month, dsr_norm)
);
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['parties','dsr_targets'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I
                        USING (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::uuid)
                        WITH CHECK (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::uuid)', t);
        EXECUTE format('DROP POLICY IF EXISTS branch_scope ON %I', t);
        EXECUTE format('CREATE POLICY branch_scope ON %I AS RESTRICTIVE FOR SELECT
                        USING ((SELECT app_branch_scope()) IS NULL OR branch_id = ANY((SELECT app_branch_scope())::uuid[]))', t);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %I TO mis_app', t);
    END LOOP;
END
$$;

-- WhatsApp number check: an admin can mistype a number, so a number reports only after its owner proves it, by
-- sending the one-time code shown in Setup from that WhatsApp (5 tries, 24 hours). Meta vouches for the sender.
ALTER TABLE users ADD COLUMN IF NOT EXISTS whatsapp_code text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS whatsapp_code_at timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS whatsapp_tries smallint NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS whatsapp_verified_at timestamptz;
CREATE OR REPLACE FUNCTION whatsapp_lookup(p_phone text)
RETURNS TABLE (tenant_id uuid, user_id uuid, email text, branch_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT tenant_id, id, email, branch_id FROM users
     WHERE whatsapp = p_phone AND is_active AND role = 'submitter' AND branch_id IS NOT NULL
       AND whatsapp_verified_at IS NOT NULL
$$;
CREATE OR REPLACE FUNCTION whatsapp_verify(p_phone text, p_code text)
RETURNS TABLE (tenant_id uuid, user_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    RETURN QUERY
    UPDATE users u SET whatsapp_verified_at = now(), whatsapp_code = NULL, whatsapp_tries = 0
     WHERE u.whatsapp = p_phone AND u.is_active AND u.role = 'submitter' AND u.whatsapp_verified_at IS NULL
       AND u.whatsapp_code = p_code AND u.whatsapp_code_at > now() - interval '24 hours' AND u.whatsapp_tries < 5
    RETURNING u.tenant_id, u.id;
    IF NOT FOUND THEN
        UPDATE users u SET whatsapp_tries = least(u.whatsapp_tries + 1, 100)
         WHERE u.whatsapp = p_phone AND u.whatsapp_verified_at IS NULL;
    END IF;
END
$$;
REVOKE ALL ON FUNCTION whatsapp_verify(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION whatsapp_verify(text, text) TO mis_app;

-- "The latest file decides the day" orders by received_at. now() is the transaction's start, so a confirm that
-- waited for another's lock got an earlier time than the file it was built on. clock_timestamp() is when the row is
-- written: the file written last is the latest.
ALTER TABLE submissions ALTER COLUMN received_at SET DEFAULT clock_timestamp();

-- Beat plan: which shops a DSR is meant to visit on which weekday (ISO 1 = Monday ... 5 = Friday, 6, 7).
CREATE TABLE IF NOT EXISTS beat_plans (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    branch_id  uuid NOT NULL REFERENCES branches(id),
    dsr        text NOT NULL,
    dsr_norm   text NOT NULL,
    weekday    smallint NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    party      text NOT NULL,
    party_norm text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, branch_id, dsr_norm, weekday, party_norm)
);
-- Company offers on a product: buy `buy_qty`, get `free_qty` free, between two dates; the company pays claim_rate a
-- free unit (empty = the product's unit price).
CREATE TABLE IF NOT EXISTS schemes (
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    code       text NOT NULL,
    name       text NOT NULL,
    sku        text NOT NULL,
    sku_norm   text NOT NULL,
    buy_qty    numeric(12,2) NOT NULL CHECK (buy_qty > 0),
    free_qty   numeric(12,2) NOT NULL CHECK (free_qty > 0),
    starts     date NOT NULL,
    ends       date NOT NULL CHECK (ends >= starts),
    claim_rate numeric(14,2) CHECK (claim_rate >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, code)
);
-- A DSR's check-in at a shop: taken only when the DSR presses the button (time, and the phone's location if the
-- DSR allows it). Not tracking. Deleted with the company's file retention.
CREATE TABLE IF NOT EXISTS visits (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  uuid NOT NULL REFERENCES tenants(id),
    branch_id  uuid NOT NULL REFERENCES branches(id),
    user_id    uuid NOT NULL REFERENCES users(id),
    dsr        text NOT NULL,
    dsr_norm   text NOT NULL,
    party      text NOT NULL,
    party_norm text NOT NULL,
    at         timestamptz NOT NULL DEFAULT clock_timestamp(),
    lat        numeric(9,6),
    lon        numeric(9,6),
    accuracy_m integer
);
CREATE INDEX IF NOT EXISTS visits_day ON visits (tenant_id, branch_id, at);
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['beat_plans','schemes','visits'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I
                        USING (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::uuid)
                        WITH CHECK (tenant_id = nullif(current_setting(''app.tenant_id'', true), '''')::uuid)', t);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO mis_app', t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['beat_plans','visits'] LOOP
        EXECUTE format('DROP POLICY IF EXISTS branch_scope ON %I', t);
        EXECUTE format('CREATE POLICY branch_scope ON %I AS RESTRICTIVE FOR SELECT
                        USING ((SELECT app_branch_scope()) IS NULL OR branch_id = ANY((SELECT app_branch_scope())::uuid[]))', t);
    END LOOP;
END
$$;
