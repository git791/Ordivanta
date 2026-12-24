#!/usr/bin/env bash
set -euo pipefail

# Automated PostgreSQL backup script for Ordivanta production deployments.
BACKUP_DIR="${BACKUP_DIR:-/var/backups/ordivanta}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
PG_URL="${POSTGRES_SYNC_URL:-postgresql://ordivanta:${POSTGRES_PASSWORD:-ordivanta_dev_pass}@localhost:5432/ordivanta}"

mkdir -p "$BACKUP_DIR"
OUT_FILE="$BACKUP_DIR/ordivanta_${TIMESTAMP}.dump"

echo "Starting PostgreSQL backup to $OUT_FILE..."
pg_dump --format=custom --no-owner --no-privileges "$PG_URL" --file="$OUT_FILE"

# Retain last 14 days of backups
find "$BACKUP_DIR" -name "ordivanta_*.dump" -type f -mtime +14 -delete
echo "Backup completed successfully: $OUT_FILE"
