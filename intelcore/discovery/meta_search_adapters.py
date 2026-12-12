"""
IntelCore Discovery Engine - Meta-Search & Indexing Adapters.
Provides pluggable adapters for:
1. YaCy (Peer-to-Peer decentralized search)
2. Mwmbl (Open-source independent search engine)
3. OpenSearch (Internal intelligence cluster index)
4. Meilisearch & Typesense (Fast full-text & filtered application search)
5. Manticore Search & Quickwit (Distributed indexers)
"""

from typing import Dict, Any, List, Optional
import httpx

class BaseSearchAdapter:
    def __init__(self, name: str, endpoint: str):
        self.name = name
        self.endpoint = endpoint.rstrip('/')
        self.client = httpx.Client(timeout=5.0)

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        raise NotImplementedError

class YaCyAdapter(BaseSearchAdapter):
    """YaCy Peer-to-Peer Search Server Adapter."""
    def __init__(self, endpoint: str = "http://localhost:8090"):
        super().__init__("YaCy_P2P", endpoint)

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            url = f"{self.endpoint}/yacysearch.json"
            resp = self.client.get(url, params={'query': query, 'maximumRecords': limit})
            if resp.status_code == 200:
                channels = resp.json().get('channels', [])
                if channels:
                    items = channels[0].get('item', [])
                    return [{'title': it.get('title'), 'url': it.get('link'), 'content': it.get('description'), 'engine': 'yacy'} for it in items]
        except Exception:
            pass
        return []

class MwmblAdapter(BaseSearchAdapter):
    """Mwmbl Independent Search Engine Adapter."""
    def __init__(self, endpoint: str = "https://mwmbl.org"):
        super().__init__("Mwmbl", endpoint)

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            url = f"{self.endpoint}/api/search"
            resp = self.client.get(url, params={'q': query})
            if resp.status_code == 200:
                res = resp.json().get('results', [])
                return [{'title': r.get('title'), 'url': r.get('url'), 'content': r.get('snippet'), 'engine': 'mwmbl'} for r in res[:limit]]
        except Exception:
            pass
        return []

class OpenSearchAdapter(BaseSearchAdapter):
    """OpenSearch Internal Intelligence Cluster Index Adapter."""
    def __init__(self, endpoint: str = "http://localhost:9200", index_name: str = "intelcore_colleges"):
        super().__init__("OpenSearch", endpoint)
        self.index_name = index_name

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            url = f"{self.endpoint}/{self.index_name}/_search"
            body = {
                "size": limit,
                "query": {
                    "multi_match": {
                        "query": query,
                        "fields": ["official_name^3", "contacts.full_name^2", "district", "city", "state"]
                    }
                }
            }
            resp = self.client.post(url, json=body)
            if resp.status_code == 200:
                hits = resp.json().get('hits', {}).get('hits', [])
                return [{'id': h['_id'], 'score': h['_score'], 'data': h['_source'], 'engine': 'opensearch'} for h in hits]
        except Exception:
            pass
        return []

class MeilisearchAdapter(BaseSearchAdapter):
    """Meilisearch Fast Full-Text Search Adapter."""
    def __init__(self, endpoint: str = "http://localhost:7700", api_key: str = "", index_name: str = "colleges"):
        super().__init__("Meilisearch", endpoint)
        self.api_key = api_key
        self.index_name = index_name

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            url = f"{self.endpoint}/indexes/{self.index_name}/search"
            headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            resp = self.client.post(url, json={"q": query, "limit": limit}, headers=headers)
            if resp.status_code == 200:
                hits = resp.json().get('hits', [])
                return [{'id': h.get('id'), 'data': h, 'engine': 'meilisearch'} for h in hits]
        except Exception:
            pass
        return []

class TypesenseAdapter(BaseSearchAdapter):
    """Typesense Search & Filtering Adapter."""
    def __init__(self, endpoint: str = "http://localhost:8108", api_key: str = "", collection: str = "colleges"):
        super().__init__("Typesense", endpoint)
        self.api_key = api_key
        self.collection = collection

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            url = f"{self.endpoint}/collections/{self.collection}/documents/search"
            headers = {"X-TYPESENSE-API-KEY": self.api_key} if self.api_key else {}
            params = {"q": query, "query_by": "official_name,city,district,state", "per_page": limit}
            resp = self.client.get(url, params=params, headers=headers)
            if resp.status_code == 200:
                hits = resp.json().get('hits', [])
                return [{'id': h.get('document', {}).get('id'), 'data': h.get('document'), 'engine': 'typesense'} for h in hits]
        except Exception:
            pass
        return []
