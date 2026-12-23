#!/bin/sh
set -eu

read_secret() {
    secret_path="/run/secrets/$1"
    if [ ! -s "$secret_path" ]; then
        echo "Required secret is missing: $secret_path" >&2
        exit 1
    fi
    tr -d '\r\n' < "$secret_path"
}

identity_password="$(read_secret identity_db_password)"
tenancy_password="$(read_secret tenancy_db_password)"
finance_password="$(read_secret finance_db_password)"
notifications_password="$(read_secret notifications_db_password)"

psql --set=ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    --set=identity_password="$identity_password" \
    --set=tenancy_password="$tenancy_password" \
    --set=finance_password="$finance_password" \
    --set=notifications_password="$notifications_password" <<'SQL'
CREATE ROLE dasso_identity LOGIN PASSWORD :'identity_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
CREATE ROLE dasso_tenancy LOGIN PASSWORD :'tenancy_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
CREATE ROLE dasso_finance LOGIN PASSWORD :'finance_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
CREATE ROLE dasso_notifications LOGIN PASSWORD :'notifications_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;

CREATE DATABASE dasso_identity OWNER dasso_identity;
CREATE DATABASE dasso_tenancy OWNER dasso_tenancy;
CREATE DATABASE dasso_finance OWNER dasso_finance;
CREATE DATABASE dasso_notifications OWNER dasso_notifications;

REVOKE CONNECT, TEMPORARY ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE template1 FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE dasso_identity FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE dasso_tenancy FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE dasso_finance FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE dasso_notifications FROM PUBLIC;

GRANT CONNECT, TEMPORARY ON DATABASE postgres TO dasso_admin;
GRANT CONNECT, TEMPORARY ON DATABASE template1 TO dasso_admin;
GRANT CONNECT, TEMPORARY ON DATABASE dasso_identity TO dasso_identity;
GRANT CONNECT, TEMPORARY ON DATABASE dasso_tenancy TO dasso_tenancy;
GRANT CONNECT, TEMPORARY ON DATABASE dasso_finance TO dasso_finance;
GRANT CONNECT, TEMPORARY ON DATABASE dasso_notifications TO dasso_notifications;
SQL
