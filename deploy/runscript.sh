#!/bin/sh

set -eu

case "${DOCKER_MODE:-}" in
    GUI|MODULE|CELERY) ;;
    *)
        echo "Invalid DOCKER_MODE: ${DOCKER_MODE:-<unset>}. Use GUI, MODULE or CELERY." >&2
        exit 64
        ;;
esac

if [ ! -d "$GEMINI_PROJECT_FOLDER" ] || [ ! -w "$GEMINI_PROJECT_FOLDER" ] || [ ! -x "$GEMINI_PROJECT_FOLDER" ]; then
    echo "Project folder must exist and be writable/searchable: $GEMINI_PROJECT_FOLDER. Check mount permissions (see deploy/README.md)." >&2
    exit 1
fi

case "$DOCKER_MODE" in
    GUI)
        exec python src/gemini_interface/app.py
        ;;
    MODULE)
        exec python src/gemini_framework/app.py
        ;;
    CELERY)
        exec celery --app src.gemini_interface.blueprint.celerytasks.celery worker --loglevel=info
        ;;
esac