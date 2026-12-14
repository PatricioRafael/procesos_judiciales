\set ON_ERROR_STOP on
\getenv app APP_PASSWORD
\getenv migrador MIGRATION_PASSWORD
\getenv copia BACKUP_PASSWORD
\getenv base POSTGRES_DB
BEGIN;
CREATE ROLE judicial_migrador LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'migrador';
CREATE ROLE judicial_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app';
CREATE ROLE judicial_respaldo LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'copia';
REVOKE ALL ON DATABASE :"base" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"base" TO judicial_app, judicial_migrador, judicial_respaldo;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO judicial_migrador;
GRANT USAGE ON SCHEMA public TO judicial_app, judicial_respaldo;
-- Las tablas y secuencias se autorizan después de cada migración.
ALTER ROLE judicial_app IN DATABASE :"base" SET search_path = public;
ALTER ROLE judicial_migrador IN DATABASE :"base" SET search_path = public;
ALTER ROLE judicial_respaldo IN DATABASE :"base" SET search_path = public;
ALTER ROLE judicial_app SET statement_timeout = '60s';
ALTER ROLE judicial_app SET lock_timeout = '5s';
ALTER ROLE judicial_app SET idle_in_transaction_session_timeout = '60s';
ALTER ROLE judicial_respaldo SET default_transaction_read_only = on;
COMMIT;
