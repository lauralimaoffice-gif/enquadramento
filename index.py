# -*- coding: utf-8 -*-
"""Ponto de entrada da Vercel: expõe o app Flask do painel (painel/servidor/app.py)."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "painel", "servidor"))
from app import app  # noqa: E402,F401
