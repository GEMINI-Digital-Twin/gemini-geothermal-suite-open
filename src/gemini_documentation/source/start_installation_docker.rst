.. _docker-installation:

Quick Start (Docker)
====================

Run the complete GEMINI stack in Docker: the GUI, framework module, Celery worker,
and supporting services. No local Python or Poetry installation is needed when
using the published image.

Minimum requirements
--------------------

* **Docker Desktop**, running Linux containers, with Docker Compose v2
* **Git**

The commands below use Windows PowerShell and run from the repository root.

Steps
-----

1. Clone the repository:

.. code-block:: powershell

   git clone https://github.com/GEMINI-Digital-Twin/gemini-geothermal-suite-open.git
   cd gemini-geothermal-suite-open

2. Configure ``deploy\.env``:

If you already have this file, edit it instead of overwriting it. Otherwise:

.. code-block:: powershell

   Copy-Item .env.template .\deploy\.env

Use the following example, replacing the example passwords. Application
connections use Docker service names, not ``localhost``. Grafana's browser-facing
URLs still use ``localhost``.

.. code-block::

   GEMINI_PLANT=geothermal_example
   GEMINI_FRONTEND_PORT=5101
   GEMINI_ADMIN_EMAIL=admin@example.com
   GEMINI_ADMIN_NAME=admin
   GEMINI_ADMIN_PASSWORD=change-me

   GEMINI_MYSQLDB_URL=mysqldb
   MYSQL_ROOT_PASSWORD=root
   MYSQL_DATABASE=gemini_database

   INFLUXDB_URL=http://influxdb:8086
   INFLUXDB_ORG=gemini
   INFLUXDB_BUCKET=gemini
   INFLUXDB_USERNAME=admin
   INFLUXDB_PASSWORD=change-me-too
   DOCKER_INFLUXDB_INIT_MODE=setup
   DOCKER_INFLUXDB_INIT_ORG=gemini
   DOCKER_INFLUXDB_INIT_BUCKET=gemini
   DOCKER_INFLUXDB_INIT_USERNAME=admin
   DOCKER_INFLUXDB_INIT_PASSWORD=change-me-too

   CELERY_BROKER_URL=redis://redis:6379/0
   CELERY_RESULT_BACKEND=redis://redis:6379/0

   MONGODB_HOST=mongodb
   MONGODB_PORT=27017
   MONGODB_USERNAME=admin
   MONGODB_PASSWORD=change-me
   MONGO_INITDB_ROOT_USERNAME=admin
   MONGO_INITDB_ROOT_PASSWORD=change-me

   LLM_MODEL_VERSION=llama3.2
   EMBED_MODEL_VERSION=snowflake-arctic-embed
   TRANSLATION_LLM_MODEL=zongwei/gemma3-translator:4b
   CHROMADB_GUI_HOST=chromadb
   CHROMADB_GUI_PORT=8000
   OLLAMA_GUI_HOST=ollama
   OLLAMA_GUI_PORT=11434
   OLLAMA_HOST=0.0.0.0:11434

   GRAFANA_URL=http://localhost:3000
   GF_SERVER_ROOT_URL=http://localhost:5101/grafana/
   GF_SERVER_SERVE_FROM_SUB_PATH=true
   GF_SECURITY_ALLOW_EMBEDDING=true
   GF_SECURITY_ADMIN_USER=admin
   GF_SECURITY_ADMIN_EMAIL=admin@example.com
   GF_SECURITY_ADMIN_PASSWORD=change-me

``MYSQL_ROOT_PASSWORD=root`` matches the current application configuration.
Keep each database's application and initialization credentials identical.
Leave ``GEMINI_PROJECT_FOLDER`` unset to use the shared Docker volume.

The default GEMINI image tag is ``latest``. To use a specific published release,
add ``GEMINI_IMAGE_TAG=1.0.5`` to ``deploy\.env``.

3. Download and start the stack:

.. code-block:: powershell

   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml pull
   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml up -d

The GUI, framework module, and Celery worker start together. There is no need to
start Python or Celery separately. Allow the databases time to initialize.

4. Open GEMINI:

Open ``http://localhost:5101`` (or your configured ``GEMINI_FRONTEND_PORT``)
and log in with ``GEMINI_ADMIN_EMAIL`` and ``GEMINI_ADMIN_PASSWORD`` from
``deploy\.env``.

5. Download models for the AI Chat Assistant:

.. code-block:: powershell

   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml exec ollama ollama pull llama3.2
   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml exec ollama ollama pull snowflake-arctic-embed
   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml exec ollama ollama pull zongwei/gemma3-translator:4b

Use the model names configured in your ``deploy\.env`` if they differ.
Skip this step if you do not use the AI Chat Assistant.

Build your own image
--------------------

To build locally instead of downloading the published GEMINI image, install
Python 3.11 and Poetry first. Install dependencies once with ``poetry install``.
The batch script calls ``ci\windows\run_documentation.bat`` before building the
image and includes the generated HTML. If documentation fails, the build stops.

.. code-block:: powershell

   .\deploy\docker_build_push.bat -BuildOnly
   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml up -d --pull never

The script tags the same image with the version in ``pyproject.toml`` and
``latest``. If you set ``GEMINI_IMAGE_TAG``, it must match that version or
``latest``. Supporting service images must already be downloaded using the
``pull`` command above.

To build and publish both tags, update the project version for a new release,
then run:

.. code-block:: powershell

   docker login ghcr.io -u YOUR_GITHUB_USERNAME
   .\deploy\docker_build_push.bat

Use a GitHub token with package-publishing permission as the login password.

Manage the stack
----------------

View logs:

.. code-block:: powershell

   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml logs -f gemini_gui gemini_celery gemini_module

Stop the stack without deleting saved data:

.. code-block:: powershell

   docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml down

.. important::
   Do not add ``-v`` to ``down`` unless you intend to delete project and database
   data. Database initialization variables only take effect when their volumes
   are first created.
