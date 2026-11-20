-- Se ejecuta solo la primera vez que se crea el volumen de PostgreSQL.
-- Base separada para las pruebas automatizadas (TEST_DATABASE_URL).
CREATE DATABASE ideator_test OWNER ideator;
