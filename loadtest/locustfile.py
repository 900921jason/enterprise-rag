"""Load test: cache-hit vs cache-miss chat latency, plus document listing.

    docker run --rm --network enterprise-rag_internal -v "$PWD/loadtest:/mnt" -w /mnt \
      locustio/locust -f locustfile.py --headless -u 10 -r 2 -t 60s \
      --host http://backend:8000 --csv /mnt/result

Requests are named "chat [cache hit]" / "chat [cache miss]" from the server's
own `done.cache_hit` flag, so Locust reports their latency separately.
"""

import json
import random
import time

from locust import HttpUser, between, events, task

# Questions that were asked before the test (warm cache) ...
HOT = [
    "MES 正式環境什麼時候可以部署？",
    "錯誤代碼 E-4012 是什麼意思？",
    "VPN 連不上怎麼辦？",
    "密碼最少要幾個字元？",
]
# ... and unique questions that always miss (a nonce defeats the cache).
COLD = [
    "ETCH-7 每小時可以處理幾片晶圓？",
    "腔體多久要做一次 wet clean？",
    "部署後錯誤率超過多少要回滾？",
]


class RagUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        r = self.client.post("/api/v1/auth/demo-token", json={"user": "lt", "department": "engineering"},
                             name="auth")  # fmt: skip
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def _chat(self, query: str) -> None:
        start = time.perf_counter()
        done, ttft, length = None, None, 0
        with self.client.post("/api/v1/chat/stream", json={"query": query}, stream=True, catch_response=True,
                              name="chat (raw)") as r:  # fmt: skip
            event = None
            for line in r.iter_lines(decode_unicode=True):
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    length += len(line)
                    if event == "token" and ttft is None:
                        ttft = (time.perf_counter() - start) * 1000
                    if event == "done":
                        done = json.loads(line[6:])
                    if event == "error":
                        r.failure(line)
                        return
            if done is None:
                r.failure("stream ended without done")
                return
            r.success()
        total = (time.perf_counter() - start) * 1000
        kind = "cache hit" if done["cache_hit"] else "cache miss"
        fire = events.request.fire
        fire(request_type="SSE", name=f"chat [{kind}] total", response_time=total, response_length=length,
             exception=None, context={})  # fmt: skip
        fire(request_type="SSE", name=f"chat [{kind}] TTFT", response_time=ttft or total, response_length=0,
             exception=None, context={})  # fmt: skip

    @task(6)
    def hot_question(self):
        self._chat(random.choice(HOT))  # noqa: S311

    @task(1)
    def cold_question(self):
        self._chat(f"{random.choice(COLD)} (#{random.randrange(10**9)})")  # noqa: S311

    @task(2)
    def list_docs(self):
        self.client.get("/api/v1/docs", name="docs list")
