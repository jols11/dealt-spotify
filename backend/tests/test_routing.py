from collections import deque
from heapq import heappush, heappop

import networkx as nx

from app.services import discover, vibe


def dijkstra(graph, source):
    """Reference for positive costs. Keep the cheapest known distance to each artist."""
    distances = {source: 0}
    queue = [(0, source)]
    while queue:
        cost, artist = heappop(queue)
        if cost != distances[artist]:
            continue
        for other, edge in graph[artist].items():
            candidate = cost + edge["weight"]
            if candidate < distances.get(other, float("inf")):
                distances[other] = candidate
                heappush(queue, (candidate, other))
    return distances


def bfs(graph, source):
    queue = deque([source])
    hops = {source: 0}
    while queue:
        tag = queue.popleft()
        for other in graph[tag]:
            if other not in hops:
                hops[other] = hops[tag] + 1
                queue.append(other)
    return hops


def test_artist_costs():
    graph = discover._genre_graph()
    for artist in graph:
        for other, expected in dijkstra(graph, artist).items():
            route = nx.shortest_path(graph, artist, other, weight="weight")
            assert nx.is_path(graph, route)
            assert nx.path_weight(graph, route, "weight") == expected


def test_genre_hops():
    graph = vibe._genre_graph()
    for tag in graph:
        assert bfs(graph, tag) == dict(nx.single_source_shortest_path_length(graph, tag))


def test_unknown_artist_cannot_modify_graph():
    graph = discover._genre_graph()
    assert discover._artist_bridge("missing", "Drake", 5) == []
    assert "missing" not in graph and nx.is_frozen(graph)


def test_same_artist():
    assert discover._artist_bridge("Drake", "Drake", 5) == []


def test_disconnected(monkeypatch):
    graph = nx.Graph()
    graph.add_nodes_from(["A", "B"])
    monkeypatch.setattr(discover, "_genre_graph", lambda: graph)
    assert discover._artist_bridge("A", "B", 5) == []
