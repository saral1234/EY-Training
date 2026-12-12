"""
Shared Azure OpenAI client for every lab.

You use `client` exactly like the normal OpenAI Python SDK:
    client.chat.completions.create(model=CHAT_MODEL, messages=[...])
    client.embeddings.create(model=EMBED_MODEL, input=[...])

Behind the scenes it adds three safety nets so the class never gets stuck:
  1. Retries with back-off on rate limits (429) and timeouts.
  2. Fail-over: if the primary Azure endpoint is down, it tries the backup
     endpoint(s) in your .env automatically.
  3. A token meter, so every lab can report how many tokens (and roughly how
     many dollars) it used.
"""
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

try:
    import openai
    from openai import OpenAI
except ImportError:  # friendly message instead of a stack trace
    sys.exit("The 'openai' package is missing. Run:  pip install -r requirements.txt")

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = next((p for p in (ROOT / ".env", ROOT.parent / ".env") if p.exists()), ROOT / ".env")
load_dotenv(ENV_FILE, override=True)  # on the lab VMs this is ~/labs/.env

def _env(*names, default=""):
    """First non-empty value among several possible variable names."""
    for n in names:
        v = os.getenv(n, "").strip().strip('"').strip("'")
        if v:
            return v
    return default


CHAT_MODEL = _env("CHAT_DEPLOYMENT", "AZURE_OPENAI_CHAT_DEPLOYMENT", "AZURE_OPENAI_DEPLOYMENT",
                  "AZURE_OPENAI_DEPLOYMENT_NAME", "CHAT_MODEL", default="gpt-4.1-mini")
EMBED_MODEL = _env("EMBED_DEPLOYMENT", "AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "AZURE_OPENAI_EMBED_DEPLOYMENT",
                   "EMBEDDING_DEPLOYMENT", "EMBED_MODEL", default="text-embedding-3-small")

# Approximate list prices in USD per 1M tokens (check the Azure pricing page before quoting).
PRICES = {"chat_in": 0.40, "chat_out": 1.60, "embed": 0.02}

METER = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "embedding_tokens": 0}


def usd_cost(meter=None):
    m = meter or METER
    return round(
        m["prompt_tokens"] / 1e6 * PRICES["chat_in"]
        + m["completion_tokens"] / 1e6 * PRICES["chat_out"]
        + m["embedding_tokens"] / 1e6 * PRICES["embed"],
        6,
    )


def _azure_base(endpoint: str) -> str:
    """Accept any Foundry / Azure OpenAI endpoint style and return the v1 base URL."""
    endpoint = endpoint.strip().strip('"').strip("'")
    if "/openai/v1" in endpoint:
        return endpoint.split("/openai/v1")[0] + "/openai/v1/"
    p = urlparse(endpoint)
    return f"{p.scheme}://{p.netloc}/openai/v1/"


def _targets():
    t = []
    for suffix in ("", "_2"):
        ep = _env(f"AZURE_OPENAI_ENDPOINT{suffix}", f"AZURE_ENDPOINT{suffix}", f"AZURE_OPENAI_BASE_URL{suffix}")
        key = _env(f"AZURE_OPENAI_API_KEY{suffix}", f"AZURE_OPENAI_KEY{suffix}", f"AZURE_API_KEY{suffix}")
        if not suffix and ep and not key:
            key = _env("OPENAI_API_KEY")
        if ep and key and "your-" not in ep:
            t.append((f"azure{suffix or '_1'}", OpenAI(base_url=_azure_base(ep), api_key=key,
                                                      max_retries=4, timeout=60), {}))
    ok = os.getenv("OPENAI_BACKUP_API_KEY")
    if ok:  # optional last-resort backup on openai.com (model names differ from Azure deployment names)
        t.append(("openai_backup", OpenAI(api_key=ok, max_retries=3, timeout=60),
                  {CHAT_MODEL: "gpt-4.1-mini", EMBED_MODEL: "text-embedding-3-small"}))
    return t


def _meter(resp):
    METER["calls"] += 1
    u = getattr(resp, "usage", None)
    if not u:
        return
    if getattr(u, "completion_tokens", None) is not None:
        METER["prompt_tokens"] += u.prompt_tokens or 0
        METER["completion_tokens"] += u.completion_tokens or 0
    else:  # embeddings report prompt_tokens only
        METER["embedding_tokens"] += getattr(u, "prompt_tokens", 0) or 0


class ContentFiltered(Exception):
    """Azure's content filter (Prompt Shields) blocked the request before the model saw it."""


_FAILOVER_ERRORS = (
    openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError,
    openai.InternalServerError, openai.AuthenticationError, openai.NotFoundError,
    openai.PermissionDeniedError,
)


class _Path:
    def __init__(self, owner, path):
        self._owner, self._path = owner, path

    def __getattr__(self, name):
        return _Path(self._owner, self._path + [name])

    def __call__(self, *args, **kwargs):
        return self._owner._call(self._path, args, kwargs)


class FailoverClient:
    """Looks like an OpenAI client; tries each configured endpoint in order."""

    def __init__(self):
        self.targets = _targets()
        self.active = None

    def __getattr__(self, name):
        return _Path(self, [name])

    def _resolve(self, client, path):
        obj = client
        try:
            for p in path:
                obj = getattr(obj, p)
            return obj
        except AttributeError:
            if path[-1] == "parse":  # older SDKs keep .parse under client.beta
                obj = client.beta
                for p in path:
                    obj = getattr(obj, p)
                return obj
            raise

    def _call(self, path, args, kwargs):
        if not self.targets:
            sys.exit(f"\nNo endpoint configured in {ENV_FILE}. Tell the trainer in chat.")
        last = None
        for idx, (name, cl, model_map) in enumerate(list(self.targets)):
            kw = dict(kwargs)
            if "model" in kw:
                kw["model"] = model_map.get(kw["model"], kw["model"])
            try:
                resp = self._resolve(cl, path)(*args, **kw)
                if self.active and self.active != name:
                    print(f"   [fail-over] now using endpoint '{name}'")
                self.active = name
                if idx:  # remember the endpoint that works so later calls go there first
                    self.targets.insert(0, self.targets.pop(idx))
                _meter(resp)
                return resp
            except openai.BadRequestError as e:
                msg = str(e)
                if "content_filter" in msg or "content management policy" in msg:
                    raise ContentFiltered("Blocked by Azure content filter") from None
                raise
            except _FAILOVER_ERRORS as e:
                last = e
                print(f"   [warning] endpoint '{name}' failed: {type(e).__name__} — trying next one...")
                time.sleep(1)
        hint = ""
        if isinstance(last, openai.NotFoundError):
            hint = f"\nHint: check CHAT_DEPLOYMENT / EMBED_DEPLOYMENT in .env match the deployment names in Foundry."
        if isinstance(last, openai.AuthenticationError):
            hint = "\nHint: your API key in .env is wrong or has a space/quote around it."
        if isinstance(last, openai.RateLimitError):
            hint = "\nHint: the class is hitting the rate limit together. Wait 30 seconds and run again."
        raise SystemExit(f"\nAll endpoints failed. Last error: {last}{hint}\nTell the trainer in chat — you will get a fast-track code.")


client = FailoverClient()
