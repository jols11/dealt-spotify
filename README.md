# Dealt

I like building playlists around two songs that feel far apart. Which tracks would make the transition feel natural? Dealt lets you choose an opener and a closer, then deals a stack of song cards. Rate tracks, save a hand or try another route.

Try **Drake Passionfruit → Phoebe Bridgers Kyoto** in demo mode. The offline catalog supports discovery without credentials. Demo IDs cannot stream. Live tracks use Spotify’s official embed, subject to availability.

## Run locally

Use Python 3.12 and Node 22. From a clean clone run `bash scripts/dev.sh` and open http://127.0.0.1:4177. The script creates a virtual environment, installs dependencies on first run and starts both services. On an existing checkout refresh dependencies manually.

For separate terminals, run these commands from the root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
mkdir -p data/local
PYTHONPATH=backend python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 4177
```

Verify API readiness at http://127.0.0.1:8765/api/health. For optional live lookup, copy `.env.example` to an untracked `.env` if absent. Configure SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET on the server, set a strong SESSION_SECRET and register http://127.0.0.1:8765/api/auth/callback for OAuth. Restart the API. Keep credentials out of the React build. The Dockerfile builds the static UI and serves it with FastAPI. Live Spotify, OAuth, playback and hosted deployment remain unverified in this pass.

## How a hand is built

```mermaid
flowchart LR
  A[React TablePage] --> B[FastAPI POST /api/discover/bridge]
  B --> C[Resolve endpoints via Spotify or demo catalog]
  C --> D[Artist stops and genre waypoints]
  D --> E[Rank candidate tracks]
  F[SQLite feedback via SQLAlchemy] --> E
  E --> G[Song cards and stack list]
```

The TypeScript client sends two track references and a target in songs or minutes. The API resolves tracks, then uses two frozen NetworkX graphs per worker. The undirected artist graph assigns cost 1 to curated FOLLOW links and 4 to other shared-genre links. Bidirectional Dijkstra selects a minimum-cost path. The genre graph uses unweighted bidirectional breadth-first search over hand-linked tags and similar pace ratings. These static graphs are separate from the directed listening transitions computed for analytics. Restart workers after editing the catalog.

The service samples stops, searches for tracks, avoids repeats and applies per-user thumbs. Unknown or disconnected artists fall back to genre and catalog options. Song count and duration are targets. No audio analysis measures tempo or listener satisfaction.

Only public Get Artist genre tuples enter the temporary RAM cache, keyed by API base and artist ID. Concurrent misses for the same key wait for one lookup. Errors, private data, tokens and search payloads stay out of this cache. GENRE_CACHE_SIZE defaults to 256 entries and GENRE_CACHE_SECONDS to 120 seconds. Set size to zero to disable storage. Expired entries become inaccessible and are reclaimed on writes or process exit. Review [Spotify developer terms](https://developer.spotify.com/terms) before deployment. Each request retries 429 responses up to three times for short delays, waits the full numeric interval, and surfaces longer or malformed delays immediately without retrying. There is no cross-worker rate limiter.

## Tests and measured results

With the virtual environment active, install development requirements and leave Spotify credentials unset.

```sh
python -m pip install -r backend/requirements-dev.txt
(cd backend && python -m pytest -q --cov=app && coverage report --include='*/services/discover.py,*/services/spotify_client.py,*/services/vibe.py')
(cd frontend && npm ci && npx vitest run && npm run build)
```

37 backend tests passed, including playlist generation, graph costs, missing artists, cache eviction bounds, expiry, concurrency, rate limits and API validation. Reference implementations in [test_routing.py](backend/tests/test_routing.py) compare Dijkstra costs and BFS hop counts against NetworkX. Coverage was 347 of 497 statements (70%) across discovery, Spotify client and genre routing. Two frontend tests and the production build passed.

The bundled catalog has **30 artists, 98 undirected edges, one component** and density 0.225. In one local ARM64 run with Python 3.12.3 and NetworkX 3.7, median / p95 times were as follows.

| Operation | Samples | Original ms | Updated ms |
|---|---:|---:|---:|
| Forced artist graph construction | 100 | 0.375 / 0.710 | 0.232 / 0.390 |
| Artist routing including stop sampling | 1,000 | 0.292 / 0.867 | 0.033 / 0.056 |
| Demo bridge POST via TestClient | 100 | 5.418 / 8.223 | 4.585 / 6.386 |

The change avoids repeated construction. Build-time variation alone provides no evidence of faster construction. The endpoint includes a seeded SQLite fixture and bypasses authentication and network transport. Artist pairs cycle through the catalog with a seven-position offset. Endpoint calls alternate two song pairs. Both use four warm-ups. Aggregate output hashes matched for artist stops, playlist IDs and genre responses.

A separate **mock** replay cycles 20 artist IDs over 200 logical calls, starting empty. The original made 200 upstream calls. The update made 20 with 180 hits and 20 misses (90% hit rate and call reduction). Live hit rates and latency remain unknown. Future work could measure request pooling and worker-wide backoff under realistic traffic.

Reproduce from a full clone with default cache settings. The same harness runs against each backend in a fresh process. Compare with [original](benchmarks/original.json) and [updated](benchmarks/current.json) aggregates.

```sh
base=$(mktemp -d)
git archive 7018cbe843bda584ccb06a64244e0bad756e695d backend | tar -x -C "$base"
PYTHONPATH="$base/backend" python benchmarks/replay.py > "$base/before.json"
PYTHONPATH=backend python benchmarks/replay.py > "$base/after.json"
python - "$base" <<'PY'
import json, pathlib, sys
a, b = [json.loads((pathlib.Path(sys.argv[1]) / name).read_text()) for name in ("before.json", "after.json")]
for key in ("route", "endpoint", "mock"):
    assert a[key]["sha256"] == b[key]["sha256"], key
    print(key, a[key], b[key])
PY
```

## License

MIT
