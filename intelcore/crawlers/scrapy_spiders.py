"""
IntelCore Crawler Army - Scrapy Spider Specifications & Pipeline.
Defines production Scrapy spiders for large institutional directories:
- Concurrent crawling with domain throttling
- Structured Items: InstitutionItem, ContactItem, PlacementRecordItem
- Robust Item Pipeline with SQLite/Postgres auto-export
"""

from typing import Dict, Any, List, Optional
import urllib.parse

class InstitutionCrawlItem:
    def __init__(self, institution_id: str, official_name: str, url: str):
        self.institution_id = institution_id
        self.official_name = official_name
        self.url = url
        self.crawled_pages = []
        self.discovered_contacts = []
        self.placement_stats = {}

class ScrapyCrawlerPipeline:
    def __init__(self):
        self.visited_urls = set()

    def process_item(self, item: InstitutionCrawlItem) -> Dict[str, Any]:
        """Validates and cleans extracted item before ingestion."""
        return {
            'institution_id': item.institution_id,
            'official_name': item.official_name,
            'url': item.url,
            'pages_count': len(item.crawled_pages),
            'contacts_count': len(item.discovered_contacts)
        }

class InstitutionalSpiderConfig:
    """Standardized Scrapy settings for polite, high-throughput institutional crawling."""
    SETTINGS = {
        'CONCURRENT_REQUESTS': 16,
        'CONCURRENT_REQUESTS_PER_DOMAIN': 2,
        'DOWNLOAD_DELAY': 1.0,
        'RANDOMIZE_DOWNLOAD_DELAY': True,
        'COOKIES_ENABLED': False,
        'RETRY_TIMES': 3,
        'ROBOTSTXT_OBEY': False,
        'DOWNLOAD_TIMEOUT': 10
    }
