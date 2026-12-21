"""Use PYTHONPATH to select the original or current backend in a fresh interpreter."""
import hashlib
import json
import platform
import statistics
import time
from unittest.mock import patch

import networkx as nx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.auth import current_user
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services import discover as d
from app.services.demo_seed import generate_demo_events


def measure(n, fn):
    samples = []
    outputs = []
    for i in range(n):
        start = time.perf_counter_ns()
        result = fn(i)
        samples.append((time.perf_counter_ns() - start) / 1e6)
        outputs.append(result)
    digest = hashlib.sha256(json.dumps(outputs, sort_keys=True).encode()).hexdigest()
    return dict(n=n, median_ms=statistics.median(samples),
                p95_ms=sorted(samples)[(95*n-1)//100], sha256=digest)


settings = get_settings()
settings.spotify_client_id = settings.spotify_client_secret = ""
g = d._genre_graph()
names = list(g)
pairs = [(artist, names[(i + 7) % len(names)]) for i, artist in enumerate(names)]


def route(i):
    return d._artist_bridge(*pairs[i % len(pairs)], 5)


def construct(i):
    builder = getattr(d._genre_graph, "__wrapped__", d._genre_graph)
    return len(builder())


db = Session(create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}))
Base.metadata.create_all(db.get_bind())
user = generate_demo_events(db, days=3, seed=3)
app.dependency_overrides[get_db] = lambda: db
app.dependency_overrides[current_user] = lambda: user
client = TestClient(app)


def deal(i):
    a, b = [("Drake Passionfruit", "Phoebe Bridgers Kyoto"), ("Cruel Summer", "Karma Police")][i % 2]
    response = client.post("/api/discover/bridge", json=dict(start=a, end=b))
    response.raise_for_status()
    return [item["spotify_id"] for item in response.json()["steps"]]


for i in range(4):
    route(i)
    deal(i)
report = dict(machine=platform.machine(), python=platform.python_version(), networkx=nx.__version__,
              nodes=len(g), edges=g.size(), components=nx.number_connected_components(g),
              density=nx.density(g), build=measure(100, construct),
              route=measure(1000, route), endpoint=measure(100, deal))

with patch.object(d.SpotifyClient, "_request", side_effect=lambda method, path: {
        "id": path.split("/")[-1], "genres": [path[-1]]}) as fetch:
    def lookup(i):
        return d._hydrate_genres(d.SpotifyClient("mock"), f"artist{i % 20}")

    replay = measure(200, lookup)
    replay.update(fetches=fetch.call_count, misses=fetch.call_count, hits=200-fetch.call_count,
                  hit_rate=1-fetch.call_count/200)
    report["mock"] = replay
print(json.dumps(report, indent=2))
