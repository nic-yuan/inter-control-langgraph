import os
from dotenv import load_dotenv

load_dotenv()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "deepseek")
LLM_TEMPERATURE = int(os.getenv("LLM_TEMPERATURE", "0"))

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

MAX_LLM_RETRIES = int(os.getenv("MAX_LLM_RETRIES", "3"))
MAX_REVIEW_REVISIONS = int(os.getenv("MAX_REVIEW_REVISIONS", "2"))

HIGH_RISK_MODES = ["即时零售平台"]
MEDIUM_RISK_MODES = ["社区驿站"]

COLLECTOR_TYPE = os.getenv("COLLECTOR_TYPE", "simulate")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
