# FYP

Behold My Awesome Project!

[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

## Settings

Moved to [settings](https://cookiecutter-django.readthedocs.io/en/latest/1-getting-started/settings.html).

## Basic Commands

### Setting Up Your Users

- To create a **normal user account**, just go to Sign Up and fill out the form. Once you submit it, you'll see a "Verify Your E-mail Address" page. Go to your console to see a simulated email verification message. Copy the link into your browser. Now the user's email should be verified and ready to go.

- To create a **superuser account**, use this command:

      uv run python manage.py createsuperuser

For convenience, you can keep your normal user logged in on Chrome and your superuser logged in on Firefox (or similar), so that you can see how the site behaves for both kinds of users.

### Type checks

Running type checks with mypy:

    uv run mypy fyp

### Test coverage

To run the tests, check your test coverage, and generate an HTML coverage report:

    uv run coverage run -m pytest
    uv run coverage html
    uv run open htmlcov/index.html

#### Running tests with pytest

    uv run pytest

### Live reloading and Sass CSS compilation

Moved to [Live reloading and SASS compilation](https://cookiecutter-django.readthedocs.io/en/latest/2-local-development/developing-locally.html#using-webpack-or-gulp).

## Deployment

The following details how to deploy this application.

### 1. System Prerequisites

Ensure the target server has the following system-level dependencies installed before deploying the application:

- **Python 3.13+** with [`uv`](https://docs.astral.sh/uv/) (or `pip`) for dependency management
- **Tesseract OCR** (`tesseract-ocr`) installed on the host OS and accessible in the system `PATH` for extracting text from uploaded supporting documents (`F003`, `F004`, `F008`)
- **Database Engine**: PostgreSQL (recommended for production) or SQLite (for single-node institutional evaluation)

### 2. Environment Variables

Configure the production environment variables (either via your server environment or `.envs/.production/.django` and `.envs/.production/.postgres` when using Cookiecutter Django's layout):

```bash
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_SECRET_KEY=<your-strong-random-secret-key>
DJANGO_ALLOWED_HOSTS=edms.yourdomain.edu.my,127.0.0.1,localhost
DJANGO_ADMIN_URL=<custom-admin-path>/
DATABASE_URL=postgres://<user>:<password>@<host>:5432/<dbname>
GROQ_API_KEY=<your-groq-api-key>
```

## 3. Standard Server Deployment
Install production dependencies:
    ```uv sync --frozen --no-dev```

Apply database migrations and collect static assets:
   ```uv run python manage.py migrate```
    ```uv run python manage.py collectstatic --noinput```

Create an initial Administrative Staff / Superuser account:
    ```uv run python manage.py createsuperuser```

Serve the application with Gunicorn:
    ```uv run gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3```

Configure a reverse proxy (Nginx / Caddy):
```
- Forward incoming HTTP/HTTPS traffic to 127.0.0.1:8000.
- Serve STATIC_ROOT (staticfiles/) via WhiteNoise or directly through Nginx at /static/.
- Serve MEDIA_ROOT (media/) directly through Nginx at /media/ so uploaded student supporting attachments and form assets remain accessible when DEBUG=False.
```

## 4. Docker Deployment (Cookiecutter Django)
If deploying with Docker Compose, ensure tesseract-ocr is included in your production Dockerfile, configure .envs/.production/, and run:
```
    docker compose -f docker-compose.production.yml up --build -d
    docker compose -f docker-compose.production.yml exec django python manage.py migrate
    docker compose -f docker-compose.production.yml exec django python manage.py createsuperuser
```
