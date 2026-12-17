"""VENOM AI — Windows Edition.

Pacote Python específico da edição Windows. Reutiliza por import os módulos
compartilhados em ``ultron.venom`` (models, vcos, code, tasks, frontier,
memory, identity, experience, …) sem alterar nenhum comportamento da edição
Kali. Tudo o que é específico do Windows (DPAPI, janela ativa, broker de
execução, armazenamento local SQLite, system health) vive aqui.

Regra de design: stdlib-only. Bibliotecas opcionais (psutil, pywin32, pydantic,
fastapi) são importadas de forma preguiçosa e com fallback — assim os testes
unitários rodam em qualquer plataforma sem exigir Windows.

Linguagem do produto final: pt-BR. Linguagem de engenharia: inglês.
"""

from __future__ import annotations

__all__ = ["__version__", "EDITION"]
__version__ = "0.1.0"
EDITION = "windows"
