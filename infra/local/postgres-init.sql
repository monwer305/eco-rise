-- Local development only. Runs once, when the Postgres volume is first created.
-- One server, one database + login per service (each service owns its database),
-- plus a *_test database per service for the test suites.
-- Credentials match each service's config.yml. Never reuse them anywhere shared.

CREATE ROLE auth_user1 LOGIN PASSWORD 'Auth123';
CREATE DATABASE auth_service_db OWNER auth_user1;
CREATE DATABASE auth_service_test OWNER auth_user1;

CREATE ROLE activity_user LOGIN PASSWORD 'activity_pass';
CREATE DATABASE activity_service_db OWNER activity_user;
CREATE DATABASE activity_service_test OWNER activity_user;

CREATE ROLE leaderboard_user LOGIN PASSWORD 'leaderboard_pass';
CREATE DATABASE leaderboard OWNER leaderboard_user;
CREATE DATABASE leaderboard_test OWNER leaderboard_user;
