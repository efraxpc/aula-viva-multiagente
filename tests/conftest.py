import os

os.environ["AULA_VIVA_LLM"] = "dummy"   # testes 100% offline e determinísticos
os.environ.pop("AULA_VIVA_FALHA", None)
os.environ.pop("AULA_VIVA_HITL_SEMPRE", None)
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["SUPABASE_DB_URL"] = ""        # força o fallback local (load_dotenv não sobrescreve)
