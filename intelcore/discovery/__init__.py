"""
intelcore.discovery
~~~~~~~~~~~~~~~~~~~
Search Discovery, Meta-Search Aggregation, Educational Registries & Common Crawl.
"""

from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.discovery.common_crawl_vane import CommonCrawlClient, VaneAISearchAdapter
from intelcore.discovery.open_data_catalog import OpenDataCatalog
from intelcore.discovery.educational_registries import EducationalRegistryValidator
from intelcore.discovery.state_directorates import StateDirectorateDiscovery

__all__ = [
    "SearxngEngine",
    "CommonCrawlClient",
    "VaneAISearchAdapter",
    "OpenDataCatalog",
    "EducationalRegistryValidator",
    "StateDirectorateDiscovery"
]
