# SupportBot AI — How to Run the Project

This guide walks you through every step needed to get SupportBot AI running locally
(development) or in production (Docker). It also covers loading the intent data, training
the NLP model, and testing accuracy.

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Clone / Open the Project](#2-clone--open-the-project)
3. [Set Up the Python Environment](#3-set-up-the-python-environment)
4. [Install Dependencies](#4-install-dependencies)
5. [Configure Environment Variables](#5-configure-environment-variables)
6. [Apply Database Migrations](#6-apply-database-migrations)
7. [Load Intent Training Data](#7-load-intent-training-data)
8. [Create an Admin User](#8-create-an-admin-user)
9. [Run the Development Server](#9-run-the-development-server)
10. [Explore the Admin Panel](#10-explore-the-admin-panel)
11. [Test the Chatbot](#11-test-the-chatbot)
12. [Run the Accuracy Test](#12-run-the-accuracy-test)
13. [Optional: Train the Rasa NLU Model](#13-optional-train-the-rasa-nlu-model)
14. [Production Deployment (Docker)](#14-production-deployment-docker)
15. [Useful Management Commands](#15-useful-management-commands)
16. [Project Structure Reference](#16-project-structure-reference)

---

## 1. Prerequisites

Make sure the following are installed on your machine:

| Tool | Minimum Version | Check Command |
|------|----------------|---------------|
| Python | 3.10+ | `python3 --version` |
| pip | 23+ | `pip --version` |
| Git | any | `git --version` |
| Docker (optional) | 24+ | `docker --version` |
| Docker Compose (optional) | 2+ | `docker compose version` |

> Rasa NLU integration is **optional**. The built-in NLTK + TF-IDF engine works
> without Rasa and requires no extra installation.

---

## 2. Clone / Open the Project

If you are downloading this project fresh:

```bash
git clone <repository-url>
cd Chatbot
```

If you already have the folder open, navigate to it:

```bash
cd /path/to/Chatbot
```

Verify the structure:

```
Chatbot/
├── core/               ← Django app (models, views, NLP)
├── supportbot/         ← Django project settings
├── rasa_project/       ← Rasa NLU files (optional)
├── templates/          ← HTML templates
├── manage.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── HOWTO.md            ← this file
```

---

## 3. Set Up the Python Environment

Create and activate a virtual environment to keep dependencies isolated:

```bash
# Create the virtual environment
python3 -m venv env

# Activate it (Linux / macOS)
source env/bin/activate

# Activate it (Windows)
env\Scripts\activate
```

Your terminal prompt should now show `(env)` at the start.

---

## 4. Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

This installs:
- Django 6.x (web framework)
- NLTK 3.9 (tokenisation and stemming)
- scikit-learn 1.6 (TF-IDF vectoriser)
- Pillow (image handling for avatars)
- Gunicorn (production WSGI server)
- WhiteNoise (static file serving)
- requests (Rasa HTTP client)

After installation, download the required NLTK corpora:

```bash
python -c "import nltk; nltk.download('punkt'); nltk.download('stopwords'); nltk.download('punkt_tab')"
```

---

## 5. Configure Environment Variables

Copy the example environment file and edit it:

```bash
cp .env.example .env
```

Open `.env` in a text editor and set these values:

```env
# Required — change this to a long random string in production
SECRET_KEY=your-very-long-random-secret-key

# Development settings
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

# Database — leave as-is for SQLite (development)
# DB_ENGINE=postgresql   ← uncomment for production
# DB_NAME=supportbot
# DB_USER=postgres
# DB_PASSWORD=yourpassword
# DB_HOST=db
# DB_PORT=5432

# Cache — leave as-is for in-memory (development)
# CACHE_BACKEND=redis    ← uncomment for production
# REDIS_URL=redis://redis:6379/1

# Rasa — only needed if using Rasa NLU
# RASA_SERVER_URL=http://localhost:5005
```

> For development you can leave most values at their defaults. Only `SECRET_KEY`
> must be changed before going to production.

---

## 6. Apply Database Migrations

Create all the necessary database tables:

```bash
python manage.py migrate
```

Expected output ends with lines like:

```
Applying core.0001_initial... OK
Applying core.0002_...      OK
```

---

## 7. Load Intent Training Data

The project ships with **25 pre-built intents** covering common guidance topics
(greetings, order tracking, refunds, shipping, accounts, passwords, technical
support, privacy, promotions, and more).

Load all intents into the database with one command:

```bash
python manage.py loaddata core/fixtures/initial_intents.json
```

Expected output:

```
Installed 25 object(s) from 1 fixture(s)
```

The NLP engine automatically picks up these intents on the next request — no
restart is needed.

### What was loaded

| Intent | Description |
|--------|-------------|
| `greet` | Welcoming users |
| `goodbye` | Farewell messages |
| `thankyou` | User expresses gratitude |
| `order_tracking` | Track an order or parcel |
| `order_cancellation` | Cancel an existing order |
| `order_modification` | Change order details |
| `refund_request` | Request a refund |
| `return_policy` | Explain the return policy |
| `shipping_information` | Shipping options and timelines |
| `delivery_issue` | Report delivery problems |
| `product_information` | Product specs and details |
| `product_availability` | Check stock availability |
| `billing_inquiry` | Invoice and billing questions |
| `payment_methods` | Accepted payment options |
| `subscription_management` | Manage subscription plans |
| `account_creation` | Sign up for an account |
| `account_deletion` | Delete an account (GDPR) |
| `password_reset` | Recover a forgotten password |
| `profile_update` | Update profile details |
| `technical_support` | Website and app technical issues |
| `contact_agent` | Escalate to a live human agent |
| `faq_general` | General frequently asked questions |
| `privacy_policy` | Data privacy and GDPR |
| `promotion_inquiry` | Discount codes and loyalty rewards |
| `complaint_submission` | File a formal complaint |

---

## 8. Create an Admin User

```bash
python manage.py create_admin
```

Follow the prompts to set a username, email, and password for the admin account.

---

## 9. Run the Development Server

```bash
python manage.py runserver
```

The server starts on `http://127.0.0.1:8000`. Open these URLs in your browser:

| URL | Description |
|-----|-------------|
| `http://127.0.0.1:8000/login/` | User login page |
| `http://127.0.0.1:8000/signup/` | New user registration |
| `http://127.0.0.1:8000/dashboard/` | User chat interface |
| `http://127.0.0.1:8000/admin-panel/` | Admin management panel |

---

## 10. Explore the Admin Panel

Log in at `http://127.0.0.1:8000/login/` with the admin credentials you created
in Step 8. Then navigate to `http://127.0.0.1:8000/admin-panel/`.

### Admin panel sections

| Section | Path | What you can do |
|---------|------|-----------------|
| Dashboard | `/admin-panel/` | View message stats, active conversations, quick links |
| Intents | `/admin-panel/intents/` | Add, edit, delete training intents and phrases |
| Responses | `/admin-panel/responses/` | Manage predefined response database |
| History | `/admin-panel/history/` | Browse all conversation transcripts |
| Analytics | `/admin-panel/analytics/` | Query trends, confidence scores, feedback ratings |
| Settings | `/admin-panel/settings/` | Bot settings, Rasa URL, live agent toggle, API tokens |
| Users | `/admin-panel/users/` | View registered users |
| Rasa | `/admin-panel/rasa/` | Train Rasa model and check NLP health |

### Adding a new intent manually

1. Go to `Admin Panel → Intents → Add Intent`.
2. Enter a unique **name** (e.g. `warranty_claim`).
3. Enter **training phrases** — one phrase per line (aim for at least 8–10 varied phrases).
4. Enter the **response text** the bot should give for this intent.
5. Check **Is active** and click **Save**.

The NLTK/TF-IDF model retrains automatically on the next incoming message.

---

## 11. Test the Chatbot

### Option A — Web UI

1. Log in as a regular user (sign up at `/signup/` if needed).
2. Go to `/dashboard/`.
3. Type a message in the chat box and press Enter.
4. The bot will respond based on the loaded intents.
5. Use the thumbs-up/down buttons to rate each response.

### Option B — REST API (curl)

First, generate an API token in the admin panel:
`Admin Panel → Settings → Mobile / REST API Tokens → Generate Token`

Then send a message:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/chat/ \
  -H "Authorization: Token <your_token>" \
  -H "Content-Type: application/json" \
  -d '{"message": "Where is my order?", "session_id": "test-session-001"}'
```

Expected response:

```json
{
  "reply": "To track your order: 1) Log in to your account...",
  "message_id": 1,
  "session_id": "test-session-001",
  "channel": "mobile"
}
```

### Option C — Standalone Chat Widget

Open `chat.html` directly in any browser — no server needed. This is a
self-contained HTML/CSS/JS chat interface for quick demos.

---

## 12. Run the Accuracy Test

The project includes **175+ labelled test queries** across all 25 intents
(stored in `core/fixtures/test_queries.json`).

### Via CLI

```bash
python manage.py test_accuracy
```

Sample output:

```
Running accuracy test with 175 queries...
Correct: 168 / 175
Accuracy: 96.00%
Results saved to database.
```

### Via Admin Panel

`Admin Panel → Analytics → Run Test`

Results are stored in the `AccuracyTestResult` table and displayed on the
analytics page with a trend chart.

> **Tip:** If accuracy is below 80%, add more varied training phrases to the
> under-performing intents in the admin panel.

---

## 13. Optional: Train the Rasa NLU Model

> Rasa integration is entirely optional. Skip this section if you're using the
> built-in NLTK/TF-IDF engine only.

### Install Rasa

```bash
pip install rasa==3.6
```

### Train the model

```bash
cd rasa_project
rasa train
cd ..
```

Training uses the data files at:
- `rasa_project/data/nlu.yml` — 25 intents, 300+ training examples
- `rasa_project/data/rules.yml` — 25 intent→response rules
- `rasa_project/data/stories.yml` — 40 single and multi-turn conversation stories
- `rasa_project/domain.yml` — full intent and response definitions

### Start the Rasa server

```bash
cd rasa_project
rasa run --enable-api --port 5005
```

### Configure SupportBot to use Rasa

In `.env` (or in `Admin Panel → Settings → Rasa URL`):

```env
RASA_SERVER_URL=http://localhost:5005
```

Restart the Django server. SupportBot will now use Rasa as the primary NLP
engine, falling back to NLTK/TF-IDF if Rasa is unreachable.

---

## 14. Production Deployment (Docker)

### Step 1 — Copy and fill in environment variables

```bash
cp .env.example .env
```

Edit `.env` and set:
- `SECRET_KEY` — long random string (e.g. `python -c "import secrets; print(secrets.token_hex(50))"`)
- `DEBUG=False`
- `ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com`
- `DB_ENGINE=postgresql` + all `DB_*` values
- `CACHE_BACKEND=redis` + `REDIS_URL`

### Step 2 — Build and start services

```bash
docker compose up --build -d
```

This starts:
- `web` — Django app on port 8000 (Gunicorn, 3 workers)
- `db` — PostgreSQL 16

### Step 3 — Run migrations inside the container

```bash
docker compose exec web python manage.py migrate
```

### Step 4 — Load intent data

```bash
docker compose exec web python manage.py loaddata core/fixtures/initial_intents.json
```

### Step 5 — Create admin user

```bash
docker compose exec web python manage.py create_admin
```

### Step 6 — Collect static files (already done in Dockerfile, but run if needed)

```bash
docker compose exec web python manage.py collectstatic --noinput
```

### Step 7 — Check the application

```bash
docker compose ps         # all services should show "Up"
docker compose logs web   # check for errors
```

Open `http://yourdomain.com:8000/login/` in a browser.

### Useful Docker commands

```bash
# Stop services
docker compose down

# Rebuild after code changes
docker compose up --build -d

# Tail logs
docker compose logs -f web

# Open a shell inside the container
docker compose exec web bash
```

---

## 15. Useful Management Commands

```bash
# Apply database migrations
python manage.py migrate

# Load the 25-intent training dataset
python manage.py loaddata core/fixtures/initial_intents.json

# Create admin user interactively
python manage.py create_admin

# Run the accuracy test suite (175 queries)
python manage.py test_accuracy

# Run accuracy test with a custom fixture
python manage.py test_accuracy --fixture path/to/custom_queries.json

# Auto-retrain from thumbs-up feedback
python manage.py retrain_from_feedback

# Open the Django interactive shell
python manage.py shell

# Check for configuration errors
python manage.py check
```

---

## 16. Project Structure Reference

```
Chatbot/
│
├── core/                          # Main Django application
│   ├── models.py                  # Intent, Conversation, Message, etc.
│   ├── views.py                   # Chat API, admin views, auth
│   ├── urls.py                    # 44 URL endpoints
│   ├── admin.py                   # Django admin registration
│   ├── backends.py                # Email-based auth backend
│   ├── nlp/
│   │   ├── intent_recognizer.py   # NLTK + TF-IDF engine
│   │   ├── entity_extractor.py    # Regex entity extraction
│   │   ├── rasa_client.py         # Rasa HTTP client
│   │   └── rasa_trainer.py        # Rasa training pipeline
│   ├── management/commands/
│   │   ├── create_admin.py
│   │   ├── test_accuracy.py
│   │   └── retrain_from_feedback.py
│   └── fixtures/
│       ├── initial_intents.json   # 25 pre-built intents (seed data)
│       └── test_queries.json      # 175 labelled test queries
│
├── supportbot/
│   ├── settings.py                # Django configuration
│   └── urls.py                    # Root URL routing
│
├── rasa_project/
│   ├── config.yml                 # Rasa pipeline config
│   ├── domain.yml                 # 25 intents + responses
│   └── data/
│       ├── nlu.yml                # 300+ NLU training examples
│       ├── rules.yml              # 25 intent→action rules
│       └── stories.yml            # 40 conversation stories
│
├── templates/                     # HTML templates (Tailwind CSS)
├── chat.html                      # Standalone chat widget
├── manage.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── HOWTO.md                       # This file
```

---

## Quick-Start Cheat Sheet

```bash
# 1. Create virtual environment
python3 -m venv env && source env/bin/activate

# 2. Install packages + NLTK data
pip install -r requirements.txt
python -c "import nltk; nltk.download('punkt'); nltk.download('stopwords'); nltk.download('punkt_tab')"

# 3. Migrate database
python manage.py migrate

# 4. Load 25 intents
python manage.py loaddata core/fixtures/initial_intents.json

# 5. Create admin
python manage.py create_admin

# 6. Start server
python manage.py runserver

# 7. Open browser
# http://127.0.0.1:8000/login/
```

---

*SupportBot AI — guidance chatbot platform built with Django, NLTK, scikit-learn.*
