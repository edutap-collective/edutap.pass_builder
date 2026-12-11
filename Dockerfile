# The management UI's single-page application.
#
# Its own stage so the runtime image never carries a Node toolchain, and so a
# Python-only change does not invalidate it: the frontend layers are cached on
# `frontend/` alone.
# ONE PLACE FOR THE PYTHON VERSION. Both stages and the copied path below are
# derived from this argument, because they have to agree: `pip install` puts the
# package under the interpreter's own directory, and the runtime stage copies
# from exactly there.
#
# Keeping them in separate literals is what broke the build of
# edutap.webhook_heidi on 2026-09-13: Renovate raised the `FROM python:` lines
# -- correctly, that is its job -- while the hard-coded
# `/usr/local/lib/python3.13/site-packages` in the COPY stayed behind, and the
# build failed with `failed to compute cache key: ... not found`. It failed at
# the next build, not at the merge.
#
# This file had the same shape and would have broken the same way at the next
# version bump. Nothing was wrong with it today -- that is exactly what made it
# worth changing.
#
# renovate: datasource=docker depName=python versioning=docker
ARG PYTHON_VERSION=3.14

FROM node:24-slim AS frontend
WORKDIR /frontend
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
# THE MOUNT POINT IS BAKED IN AT BUILD TIME. Vite writes `base` into every
# asset URL, so this has to be the same value the deployment configures as
# `Settings.ui_root_path`. If the two drift, the page loads and then fetches
# its own assets from somewhere else: a white screen, and nothing in any log
# says why.
#
# A PORTAL PATH. This is an interface a person opens, not a REST backend
# another program calls -- it belongs beside the pass designer under
# `/portale/`, not in the `/api/<domain>/<service>/v<n>` namespace. Under the
# latter the bundle would fetch `/api/wallet/assets/...` and squat on a prefix
# two other services share.
ARG EDUTAP_PASS_BUILDER_UI_ROOT_PATH=/portale/edutap-pass-builder
ENV EDUTAP_PASS_BUILDER_UI_ROOT_PATH=${EDUTAP_PASS_BUILDER_UI_ROOT_PATH}
RUN pnpm build

FROM python:${PYTHON_VERSION}-slim AS build
WORKDIR /app
# THE IMAGE INSTALLS WHAT uv.lock SAYS, the same versions the CI tested. It
# resolved fresh before: `uv pip install .` picked whatever the index offered
# on the day of the build, so an image could carry a release no CI run had
# seen -- fastapi 0.167.0 reached `main` that way on 2026-12-10.
#
# uv only translates the lock; pip installs. uv goes to its own prefix so
# that the runtime stage, which copies site-packages and /usr/local/bin,
# does not ship it. `--quiet -o` instead of stdout: under kaniko stdout can
# be non-blocking and `uv export` dies with EAGAIN.
RUN pip install --no-cache-dir --target /opt/uv uv
COPY pyproject.toml README.md uv.lock ./
RUN /opt/uv/bin/uv export --frozen --no-dev --no-emit-project --quiet -o requirements.txt
# Hashes from the lock: a file that differs from the one tested is refused.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY src ./src
# Before the install, so the built interface ends up inside the installed
# package rather than beside it.
COPY --from=frontend /src/edutap/pass_builder/ui/static ./src/edutap/pass_builder/ui/static
# The project alone: every dependency is already installed from the lock.
RUN pip install --no-cache-dir --no-deps .

FROM python:${PYTHON_VERSION}-slim
# An ARG declared before the first FROM is outside every build stage; naming
# it again here brings it into this one. Without this line the substitution
# below would silently expand to an empty string.
ARG PYTHON_VERSION
RUN useradd --create-home --uid 10001 app
COPY --from=build /usr/local/lib/python${PYTHON_VERSION}/site-packages /usr/local/lib/python${PYTHON_VERSION}/site-packages
COPY --from=build /usr/local/bin /usr/local/bin
COPY assets /app/assets
COPY migrations /app/migrations
COPY alembic.ini /app/alembic.ini
WORKDIR /app
USER app
EXPOSE 8000
# The render API. The management UI is the same image with a different factory:
#   uvicorn edutap.pass_builder.ui.app:create_ui_app --factory
# One image and two services, because they share a database, a service layer
# and a master key -- see docs/superpowers/specs/2026-09-01-management-ui-design.md.
CMD ["uvicorn", "edutap.pass_builder.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
