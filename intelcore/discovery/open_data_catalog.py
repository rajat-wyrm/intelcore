"""
intelcore.discovery.open_data_catalog
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Curated Open Data & Data Engineering Catalog Connectors.
Integrates Awesome Data Engineering, Awesome Graph Engineering,
Awesome Public Datasets, and Datasets GitHub directories.
Category 20 of the IntelCore Technology Stack.
"""

from typing import Any, Dict, List, Optional


class OpenDataCatalog:
    """
    Registry of verified open data resources, public higher-ed data dumps,
    and open-source data engineering repositories for automatic cross-referencing.
    """
    DATA_DIRECTORIES = {
        "awesome_public_datasets": {
            "name": "Awesome Public Datasets",
            "url": "https://github.com/awesomedata/awesome-public-datasets",
            "categories": ["education", "government", "economics"]
        },
        "awesome_data_engineering": {
            "name": "Awesome Data Engineering",
            "url": "https://github.com/igorbarinov/awesome-data-engineering",
            "categories": ["ingestion", "streaming", "databases", "query_engines"]
        },
        "awesome_graph_engineering": {
            "name": "Awesome Graph Engineering",
            "url": "https://github.com/rahuldave/awesome-graph-engineering",
            "categories": ["knowledge_graphs", "graph_databases", "rdf_sparql"]
        },
        "data_gov_in": {
            "name": "Open Government Data (OGD) Platform India",
            "url": "https://data.gov.in",
            "catalogs": ["higher_education", "technical_education", "nirf_reports"]
        }
    }

    @classmethod
    def get_curated_data_source(cls, category: str) -> List[Dict[str, Any]]:
        """Returns verified repository pointers for a specific data engineering domain."""
        matches = []
        for key, entry in cls.DATA_DIRECTORIES.items():
            if any(category.lower() in c for c in entry.get("categories", [])):
                matches.append(entry)
        return matches
