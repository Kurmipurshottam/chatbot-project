# Project Name

## Features
- Django Backend
- Rasa Chatbot
- Authentication
- NLP Processing

## Setup

### Clone Repo

git clone <repo-url>

### Create Virtual Environment

py -3.13 -m venv venv

### Activate

venv\Scripts\activate

### Install Requirements

pip install -r requirements.txt

### Install Rasa Requirements

pip install -r rasa_requirements.txt

### Migrate Database

python manage.py migrate

### Run Django

python manage.py runserver

### Run Rasa

rasa run --enable-api --cors "*"