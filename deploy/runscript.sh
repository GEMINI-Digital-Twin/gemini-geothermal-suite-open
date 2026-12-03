#!/bin/sh

if [ "$DOCKER_MODE" = "GUI" ]; then
    python src/gemini_interface/app.py
elif [ "$DOCKER_MODE" = "MODULE" ]; then
    python src/gemini_framework/app.py
elif [ "$DOCKER_MODE" = "CELERY" ]; then
    celery --app src.gemini_interface.blueprint.celerytasks.celery worker --loglevel=info --uid=nobody --gid=nogroup
else
    echo "unknown"
fi