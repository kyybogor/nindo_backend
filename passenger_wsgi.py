import os
import sys

# Memaksa LiteSpeed / Passenger mengaktifkan Virtual Environment Python 3.13 di Hostinger
VENV_PYTHON = '/home/u5141447/virtualenv/nindo-app/3.13/bin/python'
if sys.executable != VENV_PYTHON:
    os.execl(VENV_PYTHON, VENV_PYTHON, *sys.argv)

sys.path.insert(0, os.path.dirname(__file__))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

from config.wsgi import application