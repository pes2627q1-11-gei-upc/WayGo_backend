# Continuous Integration (CI) Guide - WayGo Backend

This document details the Continuous Integration flow configured for the `waygo-backend` repository. The goal of this process is to ensure that all new code meets quality standards (Linting/Formatting) and does not break existing features (Testing) before being merged into the main branches.

## 1. Local Commands (Validation Functions)

Before opening a Pull Request, developers must validate their code locally. Below are the available commands (executed via Docker):

### Environment Management

* **Start all services:**
  `docker compose up -d --build`

* **Stop services:**
  `docker compose down`

* **View backend logs:**
  `docker compose logs -f backend`

### Code Quality (Ruff)

Ruff is the tool responsible for ensuring Python code is well-formatted and free of common syntax errors.

* **Format code automatically:**
  `docker compose exec backend ruff format .`
  *(Applies double quotes, spacing, and standard line length).*

* **Analyze code (Linting) and apply safe fixes:**
  `docker compose exec backend ruff check . --fix`
  *(Sorts imports, detects unused variables, etc).*

### Unit and Integration Tests (Pytest)

Pytest is in charge of running the test suite on an ephemeral database.

* **Run all tests:**
  `docker compose exec backend pytest`

* **Run tests for a specific file:**
  `docker compose exec backend pytest tests/test_infra.py`

## 2. GitHub Actions Pipeline

The automated flow is triggered under the following conditions:

* When opening or updating a **Pull Request** targeting `main` or `develop`.

* When pushing directly to `main` or `develop`.

**Steps performed by the Pipeline (`test-and-lint`):**

1. Sets up Python 3.12 and caches dependencies.

2. Installs operating system dependencies (`gdal-bin`, `libgeos-dev`) for PostGIS support.

3. Installs Python requirements (`requirements/dev.txt`).

4. Runs `ruff check .` and `ruff format --check .`.

5. Runs `pytest` connecting to ephemeral PostgreSQL and Redis databases spun up by GitHub Actions.

## 3. Branch Protection Policies (Rulesets)

To guarantee project stability, the GitHub repository enforces the following restrictions on `main` and `develop`:

* **Require a pull request before merging:** Direct commits are not allowed. All changes must go through a PR with at least 1 review from another team member.

* **Require status checks to pass:** The PR cannot be merged if the `test-and-lint` GitHub Actions job fails (i.e., if Ruff detects formatting issues or any Pytest test fails).

* **Block force pushes & Restrict deletions:** Protects the commit history from accidental deletions or overwrites.