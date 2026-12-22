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

-- Row-level security on every tenant table.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users','branches','audit_log'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        -- missing setting -> NULL -> no rows visible, nothing insertable
        EXECUTE format($p$CREATE POLICY tenant_isolation ON %I
            USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)$p$, t);
    END LOOP;
END $$;

-- Login lookup runs before a tenant is known; this narrow definer function is the only RLS bypass.
CREATE OR REPLACE FUNCTION auth_lookup(p_email text)
RETURNS TABLE (id uuid, tenant_id uuid, password_hash text, role text, totp_secret text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, password_hash, role, totp_secret
      FROM users WHERE lower(email) = lower(p_email) AND is_active
$$;

-- App role: owns nothing, no BYPASSRLS, audit log is insert/select only.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mis_app') THEN
        CREATE ROLE mis_app LOGIN NOBYPASSRLS NOSUPERUSER;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO mis_app;
-- no grant on tenants: the app never lists other companies
GRANT SELECT, INSERT, UPDATE ON users, branches TO mis_app;
GRANT SELECT, INSERT ON audit_log TO mis_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM mis_app;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO mis_app;
REVOKE ALL ON FUNCTION auth_lookup(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_lookup(text) TO mis_app;
