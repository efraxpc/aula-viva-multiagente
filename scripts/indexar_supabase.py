"""Indexa as 1.303 habilidades BNCC + grade INEP no Supabase/pgvector (R20).
Requer SUPABASE_DB_URL (postgresql://postgres:...@db.<ref>.supabase.co:5432/postgres) e GOOGLE_API_KEY.

    uv run --with "psycopg[binary]" python scripts/indexar_supabase.py
Depois, com SUPABASE_DB_URL no .env, `aula_viva.dados.obter_store()` passa a usar o PGVector automaticamente.
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import aula_viva.llm  # noqa: E402,F401  (carrega chaves)
from aula_viva.dados import bncc, grade_inep  # noqa: E402

dsn = os.getenv("SUPABASE_DB_URL")
if not dsn:
    sys.exit("SUPABASE_DB_URL ausente — sem credenciais Supabase neste ambiente (o sistema usa o fallback local).")

import psycopg  # noqa: E402
from langchain_google_genai import GoogleGenerativeAIEmbeddings  # noqa: E402

emb = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001", output_dimensionality=768)
habs = bncc()
with psycopg.connect(dsn) as con:
    con.execute(pathlib.Path("infra/supabase_pgvector.sql").read_text(encoding="utf-8"))
    for i in range(0, len(habs), 100):
        lote = habs[i:i + 100]
        vets = emb.embed_documents([f"{h['codigo']} {h['texto']}" for h in lote])
        with con.cursor() as cur:
            cur.executemany("insert into bncc_habilidades values (%s,%s,%s,%s,%s,%s::vector) on conflict (codigo) do update "
                            "set embedding = excluded.embedding",
                            [(h["codigo"], h["texto"], h["ano"], h["componente"], h["pagina_pdf"], str(v)) for h, v in zip(lote, vets)])
        print(f"{i + len(lote)}/{len(habs)}")
    g = grade_inep()["competencias"]
    linhas = [(c, int(n), d) for c in g for n, d in g[c]["niveis"].items()]
    vets = emb.embed_documents([d for _, _, d in linhas])
    with con.cursor() as cur:
        cur.executemany("insert into inep_grade values (%s,%s,%s,%s::vector) on conflict do nothing",
                        [(c, n, d, str(v)) for (c, n, d), v in zip(linhas, vets)])
print("ok")
