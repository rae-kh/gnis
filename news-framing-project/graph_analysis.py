"""
Build entity-relationship graph.

For GDELT data: uses actor1_name / actor2_name already in the articles table.
For Guardian/NER data: also reads from article_entities if populated.

Run:
    python graph_analysis.py
"""

import json
import os

import networkx as nx
import psycopg2
from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def build_graph(conn):
    cur = conn.cursor()
    G = nx.Graph()

    # ── Source 1: GDELT actor pairs (already in articles table) ──────────────
    cur.execute("""
        SELECT actor1_name, actor2_name, country, query_used, COUNT(*) AS freq
        FROM articles
        WHERE actor1_name IS NOT NULL AND actor1_name <> ''
          AND actor2_name IS NOT NULL AND actor2_name <> ''
        GROUP BY actor1_name, actor2_name, country, query_used
        HAVING COUNT(*) >= 2
        ORDER BY freq DESC
        LIMIT 300
    """)
    for a1, a2, country, topic, freq in cur.fetchall():
        for name, label in [(a1, "ACTOR"), (a2, "ACTOR")]:
            if not G.has_node(name):
                G.add_node(name, entity_type="ACTOR", frequency=0, country=country or "", topic=topic or "")
            G.nodes[name]["frequency"] = G.nodes[name].get("frequency", 0) + freq
        if G.has_node(a1) and G.has_node(a2):
            if G.has_edge(a1, a2):
                G[a1][a2]["weight"] += freq
            else:
                G.add_edge(a1, a2, weight=freq)

    # ── Source 2: NER entities (populated by extract_entities.py) ────────────
    cur.execute("""
        SELECT e.entity_text, e.entity_type, COUNT(DISTINCT e.article_id) AS freq
        FROM article_entities e
        WHERE e.entity_type IN ('GPE', 'ORG', 'PERSON')
        GROUP BY e.entity_text, e.entity_type
        HAVING COUNT(DISTINCT e.article_id) >= 2
        ORDER BY freq DESC
        LIMIT 100
    """)
    for text, label, freq in cur.fetchall():
        if not G.has_node(text):
            G.add_node(text, entity_type=label, frequency=freq)

    cur.execute("""
        SELECT a.entity_text, b.entity_text, COUNT(*) AS co_count
        FROM article_entities a
        JOIN article_entities b
          ON a.article_id = b.article_id AND a.entity_text < b.entity_text
        WHERE a.entity_type IN ('GPE', 'ORG', 'PERSON')
          AND b.entity_type IN ('GPE', 'ORG', 'PERSON')
        GROUP BY a.entity_text, b.entity_text
        HAVING COUNT(*) >= 2
    """)
    for e1, e2, weight in cur.fetchall():
        if G.has_node(e1) and G.has_node(e2):
            if G.has_edge(e1, e2):
                G[e1][e2]["weight"] += weight
            else:
                G.add_edge(e1, e2, weight=weight)

    cur.close()
    return G


def compute_metrics(G):
    if len(G.nodes) == 0:
        return {}
    n = len(G.nodes)
    degree = nx.degree_centrality(G)
    betweenness = nx.betweenness_centrality(G, k=min(100, n))
    communities = list(nx.community.greedy_modularity_communities(G))
    community_map = {node: i for i, comm in enumerate(communities) for node in comm}
    return {"degree": degree, "betweenness": betweenness, "community": community_map}


conn = get_db_connection()
G = build_graph(conn)
conn.close()

print(f"Graph: {len(G.nodes)} nodes, {len(G.edges)} edges")

if len(G.nodes) == 0:
    print("No entity data yet. Run fetch_gdelt.py first, or extract_entities.py for NER.")
else:
    metrics = compute_metrics(G)
    for node in G.nodes:
        G.nodes[node]["degree_centrality"] = round(metrics.get("degree", {}).get(node, 0), 4)
        G.nodes[node]["betweenness"] = round(metrics.get("betweenness", {}).get(node, 0), 4)
        G.nodes[node]["community"] = metrics.get("community", {}).get(node, 0)

    graph_data = nx.node_link_data(G)
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "graph_data.json")
    with open(output_path, "w") as f:
        json.dump(graph_data, f)
    print(f"Saved -> {output_path}")

print("Graph analysis complete.")
