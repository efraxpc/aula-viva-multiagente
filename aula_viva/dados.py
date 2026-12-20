"""Carregamento dos dados públicos/sintéticos e RAG (vector store).

- BNCC: 1.303 habilidades do Ensino Fundamental extraídas do PDF oficial do MEC
  (https://cdn.mec.gov.br/basenacionalcomum.mec.gov.br/images/BNCC_EI_EF_110518_versaofinal_site.pdf).
- Grade INEP: Cartilha do Participante 2025 (data/inep_grade.json).
- Redações: SINTÉTICAS (data/redacoes_sinteticas.json).

Vector store (R20): `obter_store()` usa Supabase+PGVector quando `SUPABASE_DB_URL` existe
(infra/supabase_pgvector.sql); senão cai para um índice local TF-IDF (dummy/offline),
mesma interface `buscar(consulta, k, ano, componente)`. Em produção o índice está populado
(1.303 habilidades, ver docs/evidencias/supabase_pgvector.txt); os testes forçam o fallback offline.
"""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

DADOS = Path(__file__).resolve().parent.parent / "data"


@lru_cache
def bncc() -> list[dict]:
    return json.loads((DADOS / "bncc_habilidades.json").read_text(encoding="utf-8"))


@lru_cache
def bncc_por_codigo() -> dict[str, dict]:
    return {h["codigo"]: h for h in bncc()}


@lru_cache
def grade_inep() -> dict:
    return json.loads((DADOS / "inep_grade.json").read_text(encoding="utf-8"))


@lru_cache
def redacoes() -> list[dict]:
    return json.loads((DADOS / "redacoes_sinteticas.json").read_text(encoding="utf-8"))["redacoes"]


def temas() -> dict:
    return json.loads((DADOS / "redacoes_sinteticas.json").read_text(encoding="utf-8"))["temas"]


COMPONENTES = {"MA": "Matemática", "LP": "Língua Portuguesa", "CI": "Ciências", "HI": "História",
               "GE": "Geografia", "AR": "Arte", "EF": "Educação Física", "LI": "Língua Inglesa",
               "ER": "Ensino Religioso"}


def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


_STOP = set("a o e de da do das dos em no na nos nas um uma para por com que se ao aos as os ou como "
            "sua seu suas seus entre sobre sem mais ser e/ou etc".split())


def tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", normalizar(s)) if t not in _STOP and len(t) > 2]


def ano_compativel(ano: str, cod_ano: str) -> bool:
    """'06' casa com EF06.., EF67.., EF69..; códigos 'ab' com a>0 são faixas (6º–9º = '69')."""
    a = int(ano)
    if cod_ano[0] == "0":
        return int(cod_ano[1]) == a
    return int(cod_ano[0]) <= a <= int(cod_ano[1])


class LocalTfidfStore:
    """Fallback local (sem rede) — TF-IDF com cosseno. Mesma interface do PGVectorStore."""

    backend = "local-tfidf"

    def __init__(self, docs: list[dict]):
        self.docs = docs
        self.tf = [Counter(tokens(d["texto"] + " " + COMPONENTES.get(d["componente"], ""))) for d in docs]
        df = Counter(t for tf in self.tf for t in tf)
        n = len(docs)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
        self.norm = [math.sqrt(sum((v * self.idf[t]) ** 2 for t, v in tf.items())) or 1 for tf in self.tf]

    def buscar(self, consulta: str, k: int = 4, ano: str | None = None, componente: str | None = None) -> list[dict]:
        q = Counter(tokens(consulta))
        qn = math.sqrt(sum((v * self.idf.get(t, 0)) ** 2 for t, v in q.items())) or 1
        res = []
        for i, d in enumerate(self.docs):
            if componente and d["componente"] != componente:
                continue
            if ano and not ano_compativel(ano, d["ano"]):
                continue
            s = sum(q[t] * self.idf.get(t, 0) * self.tf[i][t] * self.idf.get(t, 0) for t in q) / (qn * self.norm[i])
            if s > 0:
                res.append((s, d))
        res.sort(key=lambda x: -x[0])
        return [{**d, "score": round(s, 3)} for s, d in res[:k]]


class SupabasePGVectorStore:
    """Vector store de produção (Supabase + pgvector). Requer SUPABASE_DB_URL (postgres://...) e
    a tabela criada por infra/supabase_pgvector.sql, populada por scripts/indexar_supabase.py."""

    backend = "supabase-pgvector"

    def __init__(self, dsn: str):
        import psycopg  # noqa: F401  (dependência opcional: uv add "psycopg[binary]")
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        self.dsn = dsn
        self.emb = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001", output_dimensionality=768)

    def buscar(self, consulta: str, k: int = 4, ano: str | None = None, componente: str | None = None) -> list[dict]:
        try:
            return self._buscar_pg(consulta, k, ano, componente)
        except Exception as e:  # embeddings/rede/cota fora em tempo de execução → fallback explícito por consulta
            print(f"[rag] Supabase falhou na consulta ({type(e).__name__}); usando fallback local.")
            return _store_local().buscar(consulta, k, ano, componente)

    def _buscar_pg(self, consulta: str, k: int, ano: str | None, componente: str | None) -> list[dict]:
        import psycopg
        v = self.emb.embed_query(consulta)
        a = int(ano) if ano else None
        # mesmo filtro de ano_compativel(): '06' casa com EF06.., EF67.., EF69.. (faixas 'ab' com a>0)
        sql = ("select codigo, texto, ano, componente, pagina_pdf, 1 - (embedding <=> %(v)s::vector) as score "
               "from bncc_habilidades where (%(c)s::text is null or componente = %(c)s) "
               "and (%(a)s::int is null or (left(ano, 1) = '0' and right(ano, 1)::int = %(a)s) "
               "or (left(ano, 1) <> '0' and left(ano, 1)::int <= %(a)s and right(ano, 1)::int >= %(a)s)) "
               "order by embedding <=> %(v)s::vector limit %(k)s")
        with psycopg.connect(self.dsn) as con:
            rows = con.execute(sql, {"v": str(v), "c": componente, "a": a, "k": k}).fetchall()
        return [dict(zip(["codigo", "texto", "ano", "componente", "pagina_pdf", "score"], r)) for r in rows]


@lru_cache
@lru_cache
def _store_local() -> LocalTfidfStore:
    return LocalTfidfStore(bncc())


def obter_store():
    dsn = os.getenv("SUPABASE_DB_URL")
    if dsn:
        try:
            return SupabasePGVectorStore(dsn)
        except Exception as e:  # sem driver/sem rede → fallback explícito, nunca silencioso
            print(f"[rag] Supabase indisponível ({e}); usando fallback local.")
    return LocalTfidfStore(bncc())
