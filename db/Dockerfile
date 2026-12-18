FROM postgres:15

# The official entrypoint runs these scripts on first database initialization.
COPY schema.sql /docker-entrypoint-initdb.d/001-schema.sql
COPY access_control.sql /docker-entrypoint-initdb.d/002-access-control.sql
