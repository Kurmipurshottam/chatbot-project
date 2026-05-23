# SupportBot AI — Project Setup Guide

Complete step-by-step instructions to set up this project on a fresh
system (Linux, macOS, or Windows).

The project has **two separate Python environments**:

| Environment | Folder      | Python  | Purpose                                |
|-------------|-------------|---------|----------------------------------------|
| Django app  | `env/`      | 3.13.1  | Web app, admin panel, REST API, NLTK   |
| Rasa NLU    | `rasa_env/` | 3.8.10  | Rasa 3.6 NLU server (optional)         |

> Why two envs?  Rasa 3.6 only supports Python 3.8 / 3.9 / 3.10, while
> Django 6 needs 3.10+.  Keeping them separate avoids dependency clashes.

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Get the Project](#2-get-the-project)
3. [Set Up the Django Environment (Python 3.13)](#3-set-up-the-django-environment-python-313)
4. [Configure Environment Variables](#4-configure-environment-variables)
5. [Database, Seed Data, Admin User](#5-database-seed-data-admin-user)
6. [Run the Django Server](#6-run-the-django-server)
7. [Set Up the Rasa Environment (Python 3.8)](#7-set-up-the-rasa-environment-python-38)
8. [Train and Run the Rasa Server](#8-train-and-run-the-rasa-server)
9. [Connect Django to Rasa](#9-connect-django-to-rasa)
10. [Verify Everything Works](#10-verify-everything-works)
11. [Production with Docker (optional)](#11-production-with-docker-optional)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Prerequisites

Install these tools first.

| Tool          | Version    | Check                  |
|---------------|------------|------------------------|
| Python 3.13   | 3.13.x     | `python3.13 --version` |
| Python 3.8    | 3.8.x      | `python3.8 --version`  |
| pip           | 23+        | `pip --version`        |
| Git           | any        | `git --version`        |
| Docker        | 24+ (opt.) | `docker --version`     |

### Install Python on Ubuntu / Debian

```bash
# Python 3.13 (main app)
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.13 python3.13-venv python3.13-dev

# Python 3.8 (Rasa only)
sudo apt install python3.8 python3.8-venv python3.8-dev
```

### Install Python on macOS

```bash
brew install python@3.13 python@3.8
```

### Install Python on Windows

Download both installers from <https://www.python.org/downloads/>
and tick **Add Python to PATH** during installation.

---

## 2. Get the Project

```bash
git clone <repository-url> Chatbot
cd Chatbot
```

Verify you can see these files in the folder:

```
Chatbot/
├── core/                     # Django app
├── supportbot/               # Django project settings
├── rasa_project/             # Rasa NLU data
├── templates/                # HTML templates
├── manage.py
├── requirements.txt          # Django deps (top-level)
├── requirements.lock.txt     # Django deps (exact lock)
├── rasa_requirements.txt     # Rasa deps (top-level)
├── rasa_requirements.lock.txt# Rasa deps (exact lock)
├── .env.example
└── SETUP.md                  # this file
```

---

## 3. Set Up the Django Environment (Python 3.13)

```bash
# 3.1 Create the virtual environment
python3.13 -m venv env

# 3.2 Activate it
source env/bin/activate          # Linux / macOS
# env\Scripts\activate           # Windows (PowerShell / cmd)

# 3.3 Upgrade pip
pip install --upgrade pip

# 3.4 Install dependencies (choose ONE)
pip install -r requirements.txt          # flexible — pip resolves the tree
# pip install -r requirements.lock.txt   # exact reproduction (74 pinned pkgs)

# 3.5 Download NLTK corpora (one-time, ~30 MB)
python -c "import nltk; nltk.download('punkt'); nltk.download('stopwords'); nltk.download('punkt_tab')"
```

You should see `(env)` in your prompt after activation.

---

## 4. Configure Environment Variables

```bash
cp .env.example .env
```

Open `.env` and at minimum set:

```env
SECRET_KEY=replace-with-a-long-random-string
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

# leave commented out for SQLite (dev); uncomment for Postgres (prod)
# DB_ENGINE=postgresql
# DB_NAME=supportbot
# DB_USER=postgres
# DB_PASSWORD=yourpassword
# DB_HOST=db
# DB_PORT=5432

# Rasa (fill in after Step 8)
# RASA_SERVER_URL=http://localhost:5005
```

Generate a strong secret key with:

```bash
python -c "import secrets; print(secrets.token_hex(50))"
```

---

## 5. Database, Seed Data, Admin User

Make sure the Django venv is still active, then run:

```bash
# 5.1 Apply migrations (creates SQLite db.sqlite3 by default)
python manage.py migrate

# 5.2 Load the 25 pre-built intents (≈175 training phrases)
python manage.py loaddata core/fixtures/initial_intents.json

# 5.3 Create an admin user (interactive prompt)
python manage.py create_admin
```

Expected outputs:

```
Applying core.0001_initial... OK
...
Installed 25 object(s) from 1 fixture(s)
```

---

## 6. Run the Django Server

```bash
python manage.py runserver
```

Open these URLs in a browser:

| URL                                          | Purpose                  |
|----------------------------------------------|--------------------------|
| <http://127.0.0.1:8000/signup/>              | New user registration    |
| <http://127.0.0.1:8000/login/>               | Log in                   |
| <http://127.0.0.1:8000/dashboard/>           | User chat interface      |
| <http://127.0.0.1:8000/admin-panel/>         | Admin management panel   |

At this point the project is **fully usable** with the built-in
NLTK + TF-IDF intent engine.  Rasa is optional — skip to Step 10 if you
don't need it.

---

## 7. Set Up the Rasa Environment (Python 3.8)

Open a **new terminal** (leave the Django one running) and go to the
project root.

```bash
# 7.1 Deactivate the Django env if it's active in this shell
deactivate 2>/dev/null

# 7.2 Create a Python 3.8 venv
python3.8 -m venv rasa_env

# 7.3 Activate it
source rasa_env/bin/activate          # Linux / macOS
# rasa_env\Scripts\activate           # Windows

# 7.4 Pin pip (Rasa 3.6 dislikes very new pip versions)
pip install --upgrade pip==24.0

# 7.5 Install Rasa (choose ONE)
pip install -r rasa_requirements.txt         # flexible
# pip install -r rasa_requirements.lock.txt  # exact reproduction (161 pkgs)
```

Installation takes 3–10 minutes (TensorFlow is large).  Verify:

```bash
rasa --version
# Rasa Version: 3.6.21
```

---

## 8. Train and Run the Rasa Server

Still inside the `rasa_env` venv:

```bash
# 8.1 Go to the Rasa project folder
cd rasa_project

# 8.2 (first time only) Train an NLU model from the YAML files
rasa train
# Trained model saved to models/<timestamp>.tar.gz

# 8.3 Start the Rasa HTTP API on port 5005
rasa run --enable-api --port 5005 --cors "*"
```

Leave this terminal running.  The server is up when you see:

```
Rasa server is up and running.
```

### (Optional) Action server

If you add custom Python actions later, open a third terminal:

```bash
source rasa_env/bin/activate
cd rasa_project
rasa run actions --port 5055
```

---

## 9. Connect Django to Rasa

Edit `.env` and set:

```env
RASA_SERVER_URL=http://localhost:5005
```

Restart the Django server (`Ctrl+C` then `python manage.py runserver`).

Django will now use Rasa as the primary NLU engine, and silently fall
back to the built-in NLTK/TF-IDF engine if Rasa is unreachable.

You can also change this URL at runtime in
`Admin Panel → Settings → Rasa URL`.

---

## 10. Verify Everything Works

### 10.1 Django

```bash
curl http://127.0.0.1:8000/
# should return HTML for the landing/login page
```

### 10.2 Rasa

```bash
curl http://localhost:5005/status
curl -X POST http://localhost:5005/model/parse \
     -H "Content-Type: application/json" \
     -d '{"text":"where is my order"}'
# returns { "intent": { "name": "order_tracking", ... }, ... }
```

### 10.3 End-to-end chat (REST API)

Generate an API token at
`Admin Panel → Settings → Mobile / REST API Tokens → Generate Token`,
then:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/chat/ \
  -H "Authorization: Token <your_token>" \
  -H "Content-Type: application/json" \
  -d '{"message":"where is my order","session_id":"test-001"}'
```

### 10.4 Accuracy test (175 labelled queries)

```bash
# Django venv
python manage.py test_accuracy
# Correct: 168 / 175    Accuracy: 96.00%
```

---

## 11. Production with Docker (optional)

```bash
cp .env.example .env
# edit .env: SECRET_KEY, DEBUG=False, ALLOWED_HOSTS, DB_*, REDIS_URL

docker compose up --build -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py loaddata core/fixtures/initial_intents.json
docker compose exec web python manage.py create_admin
```

| Service | Description                            |
|---------|----------------------------------------|
| `web`   | Django + Gunicorn (3 workers, port 8000) |
| `db`    | PostgreSQL 16                          |

Useful:

```bash
docker compose logs -f web      # tail logs
docker compose ps               # service status
docker compose down             # stop everything
```

> Note: the supplied `docker-compose.yml` runs only Django + Postgres.
> If you want Rasa inside Docker too, add a `rasa` service using a
> `python:3.8` base image and the same `rasa_requirements.txt`.

---

## 12. Troubleshooting

| Problem                                              | Fix                                                                 |
|------------------------------------------------------|---------------------------------------------------------------------|
| `python3.13: command not found`                      | Install Python 3.13 (Section 1)                                     |
| `python3.8: command not found`                       | Install Python 3.8 (Section 1)                                      |
| `pip install` of `rasa` fails with TensorFlow errors | Ensure Python is **3.8**, run `pip install --upgrade pip==24.0` first |
| `ModuleNotFoundError: nltk.punkt`                    | Re-run the NLTK download command in Section 3.5                     |
| `OperationalError: no such table`                    | Forgot `python manage.py migrate`                                   |
| Rasa starts but Django still returns generic replies | Check `RASA_SERVER_URL` in `.env` and restart the Django server     |
| Port 8000 / 5005 already in use                      | `runserver 8001` or `rasa run --port 5006`                          |
| `SECRET_KEY` warning in production                   | Set a real random key in `.env` (`secrets.token_hex(50)`)           |

---

## Quick-Start Cheat Sheet

```bash
# === Django (Python 3.13) ===
python3.13 -m venv env && source env/bin/activate
pip install --upgrade pip && pip install -r requirements.txt
python -c "import nltk; nltk.download('punkt'); nltk.download('stopwords'); nltk.download('punkt_tab')"
cp .env.example .env                            # edit SECRET_KEY
python manage.py migrate
python manage.py loaddata core/fixtures/initial_intents.json
python manage.py create_admin
python manage.py runserver
# → http://127.0.0.1:8000/login/

# === Rasa (Python 3.8) — new terminal ===
python3.8 -m venv rasa_env && source rasa_env/bin/activate
pip install --upgrade pip==24.0 && pip install -r rasa_requirements.txt
cd rasa_project
rasa train
rasa run --enable-api --port 5005 --cors "*"
# → http://localhost:5005/status
```

---

*SupportBot AI — Django 6 + Rasa 3.6 guidance chatbot platform.*
