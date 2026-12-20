# Dealt interview guide

## Start by explaining the problem

Imagine you have an opening track for a road trip and a closing track for the drive home. You want a few surprising discoveries in the middle, but you also want the transition to make sense. A list of songs similar to the opener can leave you far from the closer. Dealt uses both endpoints to guide discovery.

A short explanation you can give after working through the code is “I represent relationships between artists as a map. I find a low-cost route across that map, look for songs along the way and use genre suggestions when the map runs out. I measured which work the app was repeating and checked that removing it kept the same demo song choices.”

Separate the original product from this engineering pass. The original already had the React UI, Spotify integration, feedback, saved hands and NetworkX routing. The changes here reuse graphs, cache selected metadata, improve error handling, add tests and quantify performance. Never describe the demo catalog as Spotify’s network or infer listener outcomes from speed.

## Follow one request

Run the [local instructions](../README.md) without Spotify credentials. Choose **Drake Passionfruit** and **Phoebe Bridgers Kyoto**, then deal seven songs. Inspect the browser Network panel and find the bridge POST. Avoid copying cookies or authorization headers.

1. A React component is a piece of the screen with its own changing state. [TablePage](../frontend/src/pages/TablePage.tsx) collects inputs, shows a busy button, announces errors and renders the returned cards. [The TypeScript API wrapper](../frontend/src/services/api.ts) sends JSON containing start, end, unit and length. TypeScript helps catch mistakes while building the UI. The server still checks input because anyone can call it directly.
2. [FastAPI](../backend/app/api/discover.py) maps the HTTP request to a Python function. Pydantic checks field lengths, units and the 3–90 range. The session identifies a user, including demo users. A database session is the handle for reading that user’s records. SQLAlchemy maps database rows to Python objects. SQLite keeps local setup simple. Multiple write-heavy workers could justify a server database later.
3. [Discovery](../backend/app/services/discover.py) resolves IDs, Spotify links or text into track objects. The catalog client can use an authorized token. Local demo tracks support offline use. An unknown live ID without credentials cannot play. Choosing the same track twice raises an error. Two different tracks by the same artist remain valid.
4. For seven songs, two slots belong to the endpoints. The service obtains five intermediate artist stops and genre waypoints where possible. Song requests are clamped to 3–16 in the service. Minutes use duration information and a separate stopping rule. The UI should treat length as a target.
5. Each slot tries artist candidates, genre candidates and then catalog fallbacks. Sets make repeated checks for already used track IDs or blocked artists inexpensive. The API returns ordered steps with reasons. The card player can use the official embed for real IDs. Saving a hand is separate from creating a Spotify playlist in a listener’s account.

**Personalization caveat.** Trace `_prefer` and `_pick_option` together. The first removes blocked tracks and artists and sorts liked artists first. The second prioritizes eligible fresh artists where requested, then sorts the pool again using a deterministic digest of the endpoints, length, slot and candidate. That second sort can override the positive preference. The replay deliberately preserves this existing behavior. Describe negative filtering confidently and avoid promising that likes always win. A future change should test equal-freshness candidates where a liked artist loses the digest tie-break, define the desired policy, then sort by preference first and digest second. Compare the intentional playlist changes separately from performance changes.

## Learn the two algorithms on paper

A graph has nodes (things) and edges (relationships). An edge weight is the cost of taking that step. A path is a sequence of connected nodes. The name `_genre_graph` appears in two modules, so check the module before explaining it.

**Artist route in discovery.** Each node is a name from the bundled catalog. Curated FOLLOW links cost 1 in either direction. Other pairs sharing a genre cost 4. A lower total wins. Suppose A connects directly to D for 4, while A–B, B–C and C–D each cost 1. The three-step path costs 3. Counting hops would choose the expensive direct edge.

Dijkstra’s algorithm keeps the cheapest known cost to each node. Put the source into a minimum-priority queue at zero. Pop the cheapest entry and try each outgoing edge. Whenever the candidate cost improves a known cost, update it and enqueue that entry. Ignore outdated entries. Because all weights are nonnegative, extending a more expensive route cannot later reduce its accumulated cost. NetworkX’s weighted single-pair call searches from both ends. The [educational implementation](../backend/tests/test_routing.py) uses one source and checks path costs, allowing equally cheap alternatives.

**Genre route in [vibe.py](../backend/app/services/vibe.py).** Nodes are genre tags connected by curated relationships and similar hand-assigned pace values. Every step counts equally. Breadth-first search (BFS) uses a first-in, first-out queue. It visits all neighbors one hop away before expanding nodes two hops away. That ordering makes first discovery a shortest hop count. NetworkX uses a bidirectional search for the pair. Pace is a heuristic, not measured beats per minute.

The artist router removes endpoints and cycles through inner stops to fill slots. A missing artist or disconnected pair yields no inner stops, so genre search gets a chance. The original code inserted isolated unknown nodes into a new graph. A shared graph must avoid retaining those request-specific names. Catching a missing node gives the same fallback. The analytics pipeline also has directed transitions derived from listening events. Those are a separate representation with different semantics.

### Cost of the work

Use V for nodes, E for edges, G for maximum tags per artist and K for candidates at a slot.

| Operation | Typical bound | Reason |
|---|---|---|
| Build artist graph | O(V²G + E) expected time | Every artist pair undergoes a set intersection, plus curated links |
| Store adjacency | O(V + E) space | Each node and undirected edge needs storage |
| BFS | O(V + E) time, O(V) extra space | Queue each node once and scan its neighbors |
| Heap Dijkstra on a simple graph | O((V + E) log V) time | Heap work on improving an edge cost. The reference queue can hold O(E) entries including stale ones |
| Rank candidates per slot | O(K log K) time | Membership tests average O(1), then candidates are sorted |
| Genre cache lookup | Usually O(1) plus copying tags | Hash lookup with occasional expiry cleanup and eviction |

Graph construction now usually happens once per process. A first-call race can construct redundant copies before the memoized result settles. Freezing prevents structural edits. NetworkX attribute dictionaries remain mutable, so callers must also avoid editing costs. Catalog changes require a worker restart. Precomputing all pairs would add memory and invalidation complexity for little measured need.

## Why this cache has narrow boundaries

A cache remembers a previous answer. Time to live (TTL) limits how long it can be served. The key here is the configured API base plus artist ID. Get Artist has no market or query parameter in this call. Changing the endpoint or introducing market-specific behavior would require revisiting that key.

Only validated genre tuples enter a bounded cachetools TTLCache. Each caller receives a fresh list so editing a result cannot affect the next listener. The defaults are 256 entries and 120 seconds. A condition variable lets concurrent callers for one missing key wait while a worker fetches it. Unrelated keys can proceed. A failed fetch releases the waiters without storing a failure. Expiration stops reads of stale values. Physical cleanup can occur on the next mutation.

A process-local cache avoids running Redis and limits the amount stored. Four workers can still make four cold lookups. Measure that duplication before adding shared infrastructure. Persistent storage would require a fresh review of [Spotify’s developer terms](https://developer.spotify.com/terms). Never place playback history, tokens, credentials, feedback or personalized search results in this shared genre cache.

The HTTP client wraps network failures, rejects malformed JSON and avoids echoing upstream error bodies. On 429 it honors short numeric Retry-After values in full, with at most three retries. Longer or malformed delays stop this request. A caller may fall back to an empty genre list. Separate later requests can still run, so a shared cooldown is a future improvement. Blocking sleeps occupy a worker. Reusing HTTP connections with an explicit application lifecycle could help live calls, but the mock experiment did not measure it.

Keep secrets server-side in untracked configuration. Use a strong session secret and HTTPS for hosting. Avoid recording personal searches, access tokens, cookies or raw API responses. The API’s existing authentication flow is separate from this cache. A production review should also check session isolation, saved browser data on shared devices, rate limits and deletion behavior.

## Defend the numbers

Read [the replay](../benchmarks/replay.py), [original aggregates](../benchmarks/original.json) and [updated aggregates](../benchmarks/current.json). The README gives commands that extract the original backend from Git and use the same harness in fresh interpreters. The original commit is `7018cbe843bda584ccb06a64244e0bad756e695d`.

The bundled graph has 30 nodes, 98 edges and one connected component. Of 30 × 29 ÷ 2 = 435 possible unordered pairs, 98 are edges, giving density 0.225. Connectivity here says nothing about artists outside that catalog.

The stopwatch uses a monotonic high-resolution counter. Median is the middle observation, while p95 is the time at or below which 95% of observations fall, using nearest rank. Sorting the samples and taking the 950th of 1,000 gives that tail statistic.

| Local ARM64 experiment | Original median / p95 ms | Updated median / p95 ms |
|---|---:|---:|
| 100 forced graph builds | 0.375 / 0.710 | 0.232 / 0.390 |
| 1,000 artist routes | 0.292 / 0.867 | 0.033 / 0.056 |
| 100 demo HTTP bridge calls using TestClient | 5.418 / 8.223 | 4.585 / 6.386 |

Routing cycles through catalog pairs separated by seven positions. The endpoint alternates two pairs, uses seeded in-memory SQLite and overrides the current user. Each receives four warm-ups. The endpoint includes request validation, database operations, ranking and serialization. It excludes real network transport, authentication, browser rendering and Spotify. This explains why the route improvement is much larger proportionally. Construction itself was deliberately forced to estimate its cost. A single run cannot distinguish build-time variation from machine noise.

In the mock replay, 20 IDs repeat ten times. The old code fetched 200 times and the new code fetched 20 times. The 180 avoided calls divided by 200 baseline calls gives 90% reduction. Hits divided by logical lookups also gives 90% here because each miss required exactly one fetch. Retries could make those ratios differ. A workload of unique artists would have no reuse. The script compares output digests through the README check. Matching hashes cover sampled stops, returned track IDs and mock genre lists. They cannot prove every user gets the same experience.

## Testing and interview practice

The original Python suite passed 18 tests. The updated suite passed 37, alongside two frontend tests and a production UI build. The three measured service files executed 347 of 497 statements, or 70%. Statement coverage asks which lines ran. It cannot tell you whether every branch was asserted. Review [metadata tests](../backend/tests/test_metadata.py) for timeout, malformed responses, concurrent requests, expiration and bounds. The routing tests check costs and hops independently of the production algorithm. Existing demo tests exercise playlist endpoints and seeded data. Live Spotify and deployment need separate verification.

**Why choose NetworkX?** “The graph is small, and correctness matters more than implementing a custom priority queue in production. I used small reference algorithms to check the library’s answers and focused on repeated graph construction.”

**Does a lower path cost mean better music?** “It means the route fits our weights. To study listener preference I would compare two ranking policies with consenting listeners, randomize presentation order and track a predefined outcome such as which hand they would save. I would also check repeat artists and diversity.”

**What would you investigate under load?** “I would split request time into database, upstream, selection and serialization stages. I would track p95, timeouts, rate limits and cache hits without logging user identities. Then I could decide whether to pool connections, coordinate backoff or revise the cache.”

**Why keep the endpoint benchmark?** “A fast local algorithm can be a small part of a request. Measuring both scopes prevents me from presenting a routing-only improvement as the customer’s full experience.”

**How could you test a stampede?** “Block the first mock response with an event, launch multiple callers for the same artist, release the event and assert a single fetch and independent result lists. Repeat with a failing first request and verify recovery.”

### Exercises to complete without AI

1. Draw a five-node graph with two equal-cost routes. Hand-trace the heap and BFS queue. Predict which assertions should allow either route.
2. Reimplement the reference cost search from a blank file. Compare every pair against NetworkX and introduce a disconnected component.
3. Change the mock workload to 200 unique IDs. Predict hits first. Then repeat with a cache smaller than the working set and explain eviction.
4. Write the liked-artist regression test described above. Preserve the baseline, propose a tuple sort key and record which hands change. Explain why this deserves a separate product decision.
5. Run five paired replays alternating baseline order. Report ranges of medians and p95s. Explain which result you would put on a résumé and which requires live validation.
