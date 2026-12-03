# Docker build and deployment

Requirements: Docker Desktop running Linux containers, Docker Compose v2, and
Windows. Run these commands from the repository root.

For a complete configuration example, see the
[Docker quick start](../src/gemini_documentation/source/start_installation_docker.rst).

## Build locally

Install Python 3.11 and Poetry, then install the documentation dependencies once:

```powershell
poetry install
```

Build the image:

```powershell
.\deploy\docker_build_push.bat -BuildOnly
```

The script calls `ci\windows\run_documentation.bat` before Docker and includes
the generated HTML in the image. A documentation failure stops the build.
The script reads the version from `pyproject.toml` and tags the same image with
that version (currently `1.0.5`) and `latest`.

## Build and publish

```powershell
docker login ghcr.io -u YOUR_GITHUB_USERNAME
.\deploy\docker_build_push.bat
```

Use a GitHub token with package-publishing permission when Docker prompts for
the password. The script pushes the version tag first, then `latest`. Update
the version in `pyproject.toml` before publishing a new release.

## Configure and run

If you do not already have `deploy\.env`, create it and fill in the required values:

```powershell
Copy-Item .env.template .\deploy\.env
```

Use Docker service hostnames instead of `localhost` for application connections:
`mysqldb`, `influxdb`, `redis`, `mongodb`, `chromadb`, and `ollama`. Leave
`GEMINI_PROJECT_FOLDER` unset to use the shared container folder.

To select a release, add this to `deploy\.env`; omit it to use `latest`:

```dotenv
GEMINI_IMAGE_TAG=1.0.5
```

Download and start the published stack:

```powershell
docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml pull
docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml up -d
```

Or run your locally built image without downloading it:

```powershell
docker compose --env-file .\deploy\.env -f .\deploy\docker-compose-deploy.yml up -d --pull never
```

Open `http://localhost:5101` (or your configured frontend port).
