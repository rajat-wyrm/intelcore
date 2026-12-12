"""
intelcore.crawlers
~~~~~~~~~~~~~~~~~~
Web Crawling, SPA Extractions, Archiving & Headless Browsers.
"""

from intelcore.crawlers.base_crawler import BaseCrawler
from intelcore.crawlers.crawl4ai_extractor import Crawl4AIExtractor, Crawl4AiExtractor
from intelcore.crawlers.advanced_scrapers import (
    FirecrawlExtractor,
    ScraplingAdaptiveScraper,
    CollyWorkerBridge,
    WebArchivingPreservation,
    AIBrowserAutomation
)
from intelcore.crawlers.dynamic_browser import DynamicBrowserRunner
from intelcore.crawlers.url_discovery import UrlDiscoveryEngine

DynamicBrowserEngine = DynamicBrowserRunner
URLDiscoveryEngine = UrlDiscoveryEngine

__all__ = [
    "BaseCrawler",
    "Crawl4AIExtractor",
    "Crawl4AiExtractor",
    "FirecrawlExtractor",
    "ScraplingAdaptiveScraper",
    "CollyWorkerBridge",
    "WebArchivingPreservation",
    "AIBrowserAutomation",
    "DynamicBrowserRunner",
    "DynamicBrowserEngine",
    "UrlDiscoveryEngine",
    "URLDiscoveryEngine"
]
