-- Local roles mirroring MULTI_TENANCY_DESIGN §3.1: owner runs migrations; app role never bypasses RLS and owns nothing.
CREATE ROLE ns_owner LOGIN PASSWORD 'ns_owner_dev' BYPASSRLS;
CREATE ROLE ns_app   LOGIN PASSWORD 'ns_app_dev' NOBYPASSRLS;
ALTER DATABASE northstar OWNER TO ns_owner;
\connect northstar
ALTER SCHEMA public OWNER TO ns_owner;
GRANT USAGE ON SCHEMA public TO ns_app;
ALTER DEFAULT PRIVILEGES FOR ROLE ns_owner IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ns_app;
ALTER DEFAULT PRIVILEGES FOR ROLE ns_owner IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO ns_app;
-- Test databases are created by pytest-django as ns_owner.
ALTER ROLE ns_owner CREATEDB;
