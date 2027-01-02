"""Read-only snapshots shared by all viewers of one Acessília installation."""
import asyncio
import math
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx


def origin(url: str, *, authenticated: bool = False, allow_path: bool = False) -> str:
    if not url:
        return ""
    parts = urlsplit(url)
    if (parts.scheme not in {"http", "https"} or not parts.hostname
            or parts.username is not None or parts.query or parts.fragment
            or (not allow_path and parts.path not in {"", "/"})
            or (allow_path and any(segment in {".", ".."} for segment in parts.path.split("/")))
            or "\\" in url or not url.isascii()
            or any(c.isspace() for c in url)):
        raise ValueError("Use uma origem HTTP(S) sem caminho, credenciais ou parâmetros.")
    if authenticated and parts.scheme != "https" and parts.hostname not in {"127.0.0.1", "::1"}:
        raise ValueError("O Core remoto com credencial exige HTTPS.")
    return str(httpx.URL(url)).rstrip("/")


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError
    return value


def seconds(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError
    return value


def label(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w./:+-]{1,96}", value) else None


def core_health(data):
    if data["status"] != "ok" or type(data["model_reachable"]) is not bool:
        raise ValueError
    return {"queue": count(data["queue_size"]), "model": label(data.get("model_name")),
            "reachable": data["model_reachable"], "commit": label(data.get("git_commit"))}


def toolbox_health(data):
    if data["status"] != "healthy":
        raise ValueError
    return {"version": label(data.get("version"))}


def totals(data):
    total, done, errors = (count(data[key]) for key in ("total", "sucesso", "erros"))
    if done + errors > total:
        raise ValueError
    return {"total": total, "done": done, "errors": errors,
            "mean": seconds(data["tempo_medio_segundos"]) if done else None}


def history(rows):
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError
    jobs = {}
    for row in rows:
        task = row["task_id"]
        state = row["status"]
        if not re.fullmatch("[a-f0-9]{32}", task) or state not in {"done", "error", "processing", "cancelled"}:
            raise ValueError
        # Ignore file names, error text, document summaries and arbitrary extra fields.
        jobs[task] = {"id": task, "state": state, "extension": label(row.get("extensao")),
                      "pipeline": label(row.get("pipeline")),
                      "seconds": seconds(row["tempo_segundos"]) if state == "done" else None}
    return list(jobs.values())


class Monitor:
    def __init__(self, client: httpx.AsyncClient, core="", toolbox="", token=""):
        core = origin(core, authenticated=bool(token))
        toolbox = origin(toolbox, allow_path=True)
        self.client = client
        self.token = token
        self.sources = {
            "core": (core, "/api/v1/health", core_health, 30),
            "toolbox": (toolbox, "/v1/health", toolbox_health, 60),
            "stats": (core, "/api/v1/stats", totals, 60),
            "history": (core, "/api/v1/history?limit=100", history, 60),
        }
        self.cache = {}
        self.due = {}
        self.lock = asyncio.Lock()
        self.previous = set()
        self.gap = False

    async def snapshot(self):
        async with self.lock:
            for name, (base, path, parse, interval) in self.sources.items():
                protected = name in {"stats", "history"}
                if not base or (protected and not self.token):
                    self.cache[name] = {"state": "missing_url" if not base else "missing_token"}
                    continue
                if time.monotonic() < self.due.get(name, 0):
                    continue
                headers = {"Authorization": f"Bearer {self.token}"} if protected else {}
                try:
                    async with asyncio.timeout(15):
                        result = await self.client.get(base + path, headers=headers, follow_redirects=False)
                    result.raise_for_status()
                    data = parse(result.json())
                    if name == "history":
                        ids = {job["id"] for job in data}
                        if self.previous and len(data) == 100 and ids.isdisjoint(self.previous):
                            self.gap = True
                        self.previous = ids
                    entry = {"state": "ok", "data": data}
                except httpx.HTTPStatusError as exc:
                    entry = {"state": "http_error", "code": exc.response.status_code}
                except (httpx.HTTPError, TimeoutError):
                    entry = {"state": "unreachable"}
                except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                    entry = {"state": "invalid"}
                entry["checked"] = datetime.now(timezone.utc).isoformat()
                self.cache[name] = entry
                self.due[name] = time.monotonic() + interval
            return {**self.cache, "possible_gap": self.gap}
