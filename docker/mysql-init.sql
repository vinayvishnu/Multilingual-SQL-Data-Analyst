-- Create dedicated users: one for ingestion (DDL/DML), one read-only for agent SQL execution.
CREATE USER IF NOT EXISTS 'sql_app'@'%' IDENTIFIED BY 'apppass';
CREATE USER IF NOT EXISTS 'sql_ro'@'%' IDENTIFIED BY 'roselect';

-- Database is created by docker-compose MYSQL_DATABASE; grant on it.
GRANT ALL PRIVILEGES ON `sql_agent`.* TO 'sql_app'@'%';
GRANT SELECT ON `sql_agent`.* TO 'sql_ro'@'%';

FLUSH PRIVILEGES;
