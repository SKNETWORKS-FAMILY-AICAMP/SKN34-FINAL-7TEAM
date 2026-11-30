\getenv application_password CAIFE_POSTGRES_PASSWORD
CREATE ROLE caife LOGIN PASSWORD :'application_password';
ALTER DATABASE caife OWNER TO caife;
ALTER SCHEMA public OWNER TO caife;
