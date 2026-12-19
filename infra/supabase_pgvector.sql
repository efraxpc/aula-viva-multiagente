-- Vector store de produção do Aula Viva (R20) — Supabase + pgvector.
-- Rodar no SQL Editor do projeto Supabase; depois: uv run python scripts/indexar_supabase.py
create extension if not exists vector;

create table if not exists bncc_habilidades (
  codigo      text primary key,          -- ex.: EF06MA07
  texto       text not null,
  ano         text not null,             -- '06' ou faixa '69'
  componente  text not null,             -- MA, LP, CI, ...
  pagina_pdf  int,
  embedding   vector(768)                -- gemini-embedding-001 com output_dimensionality=768
);
create index if not exists bncc_habilidades_hnsw on bncc_habilidades using hnsw (embedding vector_cosine_ops);

create table if not exists inep_grade (
  competencia text,
  nivel       int,
  descritor   text,
  embedding   vector(768),
  primary key (competencia, nivel)
);

-- RLS: somente o backend (service role) lê/escreve; nenhum dado de aluno é armazenado aqui.
alter table bncc_habilidades enable row level security;
alter table inep_grade enable row level security;

-- Pedro Escolar: políticas FICTÍCIAS de compras escolares (data/politicas_compras_escolares/*.md), 1 linha por seção.
create table if not exists politicas_compras_escolares (
  fonte_id   text primary key,               -- ex.: ESC-ORC-01#aprovacao-da-coordenacao
  fonte      text not null,
  secao      text not null,
  texto      text not null,
  embedding  vector(768)
);
alter table politicas_compras_escolares enable row level security;
