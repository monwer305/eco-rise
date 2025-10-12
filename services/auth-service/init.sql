CREATE ROLE auth_user1 WITH LOGIN PASSWORD 'Auth123';

CREATE DATABASE auth_service_db OWNER auth_user1;

GRANT ALL PRIVILEGES ON DATABASE auth_service_db TO auth_user1;
