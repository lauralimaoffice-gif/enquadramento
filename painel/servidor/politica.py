# -*- coding: utf-8 -*-
"""Regras de senha e de nome de usuário (usadas pelo servidor e pelo usuarios.py)."""
import re, datetime as dt
from werkzeug.security import check_password_hash

MIN_SENHA = 10
DIAS_SENHA_INICIAL = 7   # a senha inicial (troca obrigatória) deixa de valer depois disso

def senha_inicial_expirada(reg, agora=None):
    """True se o usuário ainda está com a senha inicial e ela passou do prazo."""
    if not reg or not reg.get("trocar_senha"):
        return False
    s = str(reg.get("senha_em") or "").replace("Z", "+00:00")
    try:
        quando = dt.datetime.fromisoformat(s)
    except ValueError:
        return True   # sem data confiável: trata como expirada (o administrador gera outra)
    if quando.tzinfo is None:
        quando = quando.replace(tzinfo=dt.timezone.utc)
    agora = agora or dt.datetime.now(dt.timezone.utc)
    return agora - quando > dt.timedelta(days=DIAS_SENHA_INICIAL)

def gerar_senha_inicial():
    """Senha inicial aleatória e individual (16 caracteres, letras e números)."""
    import secrets, string
    alfa = string.ascii_letters + string.digits
    while True:
        s = "".join(secrets.choice(alfa) for _ in range(16))
        if any(c.isdigit() for c in s) and any(c.isalpha() for c in s):
            return s
# senhas óbvias que nunca podem ser escolhidas como senha definitiva
# (a senha inicial distribuída NÃO entra aqui: repetir a senha atual já é recusado pela comparação com o hash)
PROIBIDAS = {"1234567890", "12345678910", "0123456789", "senha12345", "igam123456",
             "minasgerais", "qwertyuiop", "1q2w3e4r5t", "abcdefghij", "1111111111", "0000000000"}

def normalizar_usuario(u):
    return (u or "").strip().lower()

def validar_nova_senha(usuario, nova, hash_atual=None):
    """Devolve a mensagem de erro, ou None se a senha for aceitável."""
    if len(nova) < MIN_SENHA:
        return f"A nova senha precisa ter pelo menos {MIN_SENHA} caracteres."
    if len(nova) > 128:
        return "A nova senha pode ter no máximo 128 caracteres."
    if not re.search(r"[A-Za-zÀ-ÿ]", nova) or not re.search(r"\d", nova):
        return "Use letras e números na nova senha."
    base = usuario.split("@")[0]
    if nova.lower() in PROIBIDAS or nova.lower() in (usuario.lower(), base.lower()) or len(set(nova)) < 4:
        return "Essa senha é fácil de adivinhar. Escolha outra."
    if hash_atual and check_password_hash(hash_atual, nova):
        return "A nova senha precisa ser diferente da atual."
    return None
