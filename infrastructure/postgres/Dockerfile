FROM postgres:17.12

COPY init-databases.sh /docker-entrypoint-initdb.d/10-init-databases.sh
RUN chmod 0555 /docker-entrypoint-initdb.d/10-init-databases.sh
