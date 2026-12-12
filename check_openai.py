import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).with_name(".env"))

if not os.getenv("OPENAI_API_KEY"):
    raise RuntimeError("OpenAI API key is missing.")

client = OpenAI()

response = client.responses.create(
    model=os.environ["OPENAI_MODEL"],
    input="Reply only with: FinSight AI connected successfully.",
    max_output_tokens=100,
    store=False,
)

print(response.output_text)