"""
IntelCore Armies - Web Intelligence Army.
Autonomous web discovery and deep institutional crawler:
- Traverses key subpaths (/placement, /tpo, /contact, /mandatory-disclosure)
- Flattens Next.js SPA state (__NEXT_DATA__) & JSON-LD
- Parses PDF documents (annual reports, brochures)
"""

import urllib.parse
from typing import Dict, Any, List, Optional
from intelcore.crawlers.base_crawler import BaseCrawler
from intelcore.crawlers.crawl4ai_extractor import Crawl4AiExtractor
from intelcore.documents.pymupdf_parser import FastPdfParser

class WebArmy:
    def __init__(self):
        self.crawler = BaseCrawler()

    def crawl_institutional_portal(self, base_url: str, max_subpaths: int = 5) -> List[Dict[str, Any]]:
        """
        Crawls the home page and high-priority sublinks of an institution.
        """
        crawled = []
        visited = set()
        queue = [base_url]

        priority_keywords = ['placement', 'tpo', 'contact', 'faculty', 'about', 'mandatory']
        parsed_base = urllib.parse.urlparse(base_url)
        base_domain = parsed_base.netloc.lower()

        while queue and len(crawled) < max_subpaths:
            current_url = queue.pop(0)
            if current_url in visited:
                continue
            visited.add(current_url)

            page = self.crawler.fetch(current_url)
            if not page:
                continue

            content_type = page.get('content_type', '')
            if 'pdf' in content_type or current_url.lower().endswith('.pdf'):
                pdf_res = FastPdfParser.extract_text_from_bytes(page['bytes'])
                crawled.append({
                    'url': current_url,
                    'type': 'PDF',
                    'title': pdf_res.get('title') or current_url.split('/')[-1],
                    'text': pdf_res.get('full_text', ''),
                    'markdown': f"# PDF Document\n\n{pdf_res.get('full_text', '')}"
                })
            else:
                md_res = Crawl4AiExtractor.html_to_clean_markdown(page['text'])
                crawled.append({
                    'url': current_url,
                    'type': 'HTML',
                    'title': md_res['title'],
                    'text': md_res['markdown'],
                    'markdown': md_res['markdown']
                })

                # Find internal priority links
                import bs4
                soup = bs4.BeautifulSoup(page['text'], 'html.parser')
                for a in soup.find_all('a', href=True):
                    href = a['href'].strip()
                    full = urllib.parse.urljoin(current_url, href)
                    p_full = urllib.parse.urlparse(full)
                    if p_full.netloc.lower() == base_domain and any(k in p_full.path.lower() for k in priority_keywords):
                        if full not in visited and full not in queue:
                            queue.append(full)

        return crawled
