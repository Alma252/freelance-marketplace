"""
Talks to the language model over the OpenAI-compatible "chat completions" API.

Both free options of this project offer that API, so only the settings differ:
  * Ollama on this machine          AI_BASE_URL=http://127.0.0.1:11434/v1
  * Cloudflare Workers AI           AI_BASE_URL=https://api.cloudflare.com/client/v4/accounts/<id>/ai/v1

Semantic search uses the "embeddings" API of the same service (model AI_EMBED_MODEL).
"""
import json
import logging
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings

logger = logging.getLogger(__name__)

EMBED_TIMEOUT = 30  # a search must not hang as long as a chat answer may


class AIError(Exception):
    """`str(e)` is a Persian message that is safe to show to the user."""


def _post(payload, path="chat/completions", timeout=None):
    headers = {"Content-Type": "application/json"}
    if settings.AI_API_KEY:
        headers["Authorization"] = f"Bearer {settings.AI_API_KEY}"
    request = Request(
        f"{settings.AI_BASE_URL}/{path}",
        data=json.dumps(payload).encode(), headers=headers,
    )
    with urlopen(request, timeout=timeout or settings.AI_TIMEOUT) as response:
        return json.load(response)


def complete(messages, schema=None):
    """
    Returns the answer of the model as text. With `schema` (a JSON schema) the model is
    asked to answer in that format; the caller must still validate the answer.
    """
    if not settings.AI_BASE_URL:
        raise AIError("دستیار هوشمند روی این سرور فعال نشده است.")
    payload = {"model": settings.AI_MODEL, "messages": messages, "temperature": 0.4,
               "max_tokens": settings.AI_MAX_TOKENS}
    if settings.AI_REASONING_EFFORT:
        payload["reasoning_effort"] = settings.AI_REASONING_EFFORT
    if settings.AI_DISABLE_THINKING:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    if schema:
        payload["response_format"] = {
            "type": "json_schema", "json_schema": {"name": "answer", "schema": schema},
        }
    try:
        answer = _post(payload)
        choice = answer["choices"][0]
        text = choice["message"]["content"] or ""
    except HTTPError as e:
        logger.error("AI service answered %s: %s", e.code, e.read(500))
        if e.code == 429:
            raise AIError("سهمیه‌ی رایگان دستیار فعلاً تمام شده است. کمی بعد دوباره تلاش کنید.") from e
        raise AIError("دستیار الان پاسخ نمی‌دهد. کمی بعد دوباره تلاش کنید.") from e
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:  # network, timeout, bad JSON
        logger.error("AI service failed: %r", e)
        raise AIError("دستیار الان در دسترس نیست. کمی بعد دوباره تلاش کنید.") from e

    if choice.get("finish_reason") == "length":  # cut off in the middle
        logger.warning("AI answer was longer than AI_MAX_TOKENS")
        raise AIError("پاسخ دستیار ناتمام ماند. درخواست را کوتاه‌تر بنویسید یا دوباره تلاش کنید.")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if not text:
        raise AIError("دستیار پاسخی نداد. درخواست را کمی واضح‌تر بنویسید.")
    return text


def embed(texts):
    """One vector (list of floats) for each text."""
    try:
        answer = _post(
            {"model": settings.AI_EMBED_MODEL, "input": texts},
            path="embeddings", timeout=EMBED_TIMEOUT,
        )
        vectors = [d["embedding"] for d in sorted(answer["data"], key=lambda d: d["index"])]
        if len(vectors) != len(texts):
            raise ValueError("wrong number of vectors")
    except HTTPError as e:
        logger.error("Embedding service answered %s: %s", e.code, e.read(500))
        raise AIError("جست‌وجوی معنایی الان در دسترس نیست.") from e
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.error("Embedding service failed: %r", e)
        raise AIError("جست‌وجوی معنایی الان در دسترس نیست.") from e
    return vectors


def parse_json(text):
    """The JSON object inside an answer, also when the model wrapped it in ``` or text."""
    start, end = text.find("{"), text.rfind("}")
    try:
        value = json.loads(text[start:end + 1])
    except ValueError as e:
        raise AIError("پاسخ دستیار کامل نبود. دوباره تلاش کنید.") from e
    return value
