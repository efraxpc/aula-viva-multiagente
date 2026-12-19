"""R20 — integração real com Supabase + pgvector (opt-in: AULA_VIVA_TESTE_SUPABASE=1).

O conftest zera SUPABASE_DB_URL para manter a suíte offline; aqui a URL é lida direto do .env.
    AULA_VIVA_TESTE_SUPABASE=1 uv run pytest -q tests/test_supabase_integracao.py
"""
import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

DSN = dotenv_values(Path(__file__).resolve().parent.parent / ".env").get("SUPABASE_DB_URL") or ""
pytestmark = pytest.mark.skipif(not (os.getenv("AULA_VIVA_TESTE_SUPABASE") == "1" and DSN),
                                reason="integração Supabase é opt-in (AULA_VIVA_TESTE_SUPABASE=1 + SUPABASE_DB_URL no .env)")


def test_r20_supabase_pgvector_indexado_e_filtra_ano():
    import psycopg
    import aula_viva.llm  # noqa: F401  (carrega GOOGLE_API_KEY do .env para os embeddings)
    from aula_viva.dados import SupabasePGVectorStore, ano_compativel

    with psycopg.connect(DSN) as con:
        assert con.execute("select count(*) from bncc_habilidades where embedding is not null").fetchone()[0] == 1303
    res = SupabasePGVectorStore(DSN).buscar("frações equivalentes", k=4, ano="06", componente="MA")
    assert res[0]["codigo"] == "EF06MA07"
    assert all(r["componente"] == "MA" and ano_compativel("06", r["ano"]) for r in res)
