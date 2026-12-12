"""
intelcore.fabric.governance_fabric
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Data Governance, Metadata & Lineage Fabric.
Implements OpenLineage specification event emitters and
DataHub-style metadata provenance, schema assertions, and DPDP Act compliance tags.
"""

import datetime
import json
import logging
import uuid
from typing import Any, Dict, List, Optional

logger = logging.getLogger("intelcore.fabric.governance")


class OpenLineageTracker:
    """
    OpenLineage standard-compliant event tracker.
    Traces job executions, input datasets, and output deliverables.
    """
    def __init__(self, namespace: str = "intelcore.intelligence", job_name: str = "college_mining_orchestrator"):
        self.namespace = namespace
        self.job_name = job_name

    def create_run_event(
        self,
        event_type: str = "START",
        run_id: Optional[str] = None,
        inputs: Optional[List[Dict[str, str]]] = None,
        outputs: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, Any]:
        """
        Builds OpenLineage RunEvent compliant JSON structure.
        Event types: START, RUNNING, COMPLETE, FAIL, ABORT.
        """
        run_id = run_id or str(uuid.uuid4())
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

        in_datasets = []
        if inputs:
            for item in inputs:
                in_datasets.append({
                    "namespace": item.get("namespace", self.namespace),
                    "name": item.get("name", "source_registry"),
                    "facets": {}
                })

        out_datasets = []
        if outputs:
            for item in outputs:
                out_datasets.append({
                    "namespace": item.get("namespace", self.namespace),
                    "name": item.get("name", "master_intelligence_vault"),
                    "facets": {
                        "schema": {
                            "_producer": "https://github.com/intelcore",
                            "_schemaURL": "https://intelcore.ai/schema/v1/dataset.json"
                        }
                    }
                })

        return {
            "eventType": event_type.upper(),
            "eventTime": now_iso,
            "run": {
                "runId": run_id,
                "facets": {
                    "nominalTime": {
                        "_producer": "intelcore.openlineage",
                        "nominalStartTime": now_iso
                    }
                }
            },
            "job": {
                "namespace": self.namespace,
                "name": self.job_name,
                "facets": {}
            },
            "inputs": in_datasets,
            "outputs": out_datasets,
            "producer": "https://github.com/intelcore/fabric/governance"
        }


class DataHubProvenanceModel:
    """
    DataHub-compatible metadata entity builder.
    Constructs DatasetSnapshots, Ownership, and DPDP Act 2025 compliance tags.
    """
    @staticmethod
    def create_dataset_metadata(
        dataset_name: str,
        platform: str = "duckdb",
        env: str = "PROD",
        compliance_tags: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Builds DataHub dataset aspect metadata dictionary.
        """
        urn = f"urn:li:dataset:(urn:li:dataPlatform:{platform},{dataset_name},{env})"
        tags = compliance_tags or [
            "DPDP_Act_2025_Public_Interest",
            "Zero_Fabrication_Enforced",
            "Grounded_Evidence_Rule_4"
        ]

        return {
            "urn": urn,
            "platform": platform,
            "name": dataset_name,
            "origin": env,
            "aspects": {
                "ownership": {
                    "owners": [{"owner": "urn:li:corpuser:tpo_researcher", "type": "TECHNICAL_OWNER"}]
                },
                "globalTags": {
                    "tags": [{"tag": f"urn:li:tag:{t}"} for t in tags]
                },
                "dataContract": {
                    "qualityRules": [
                        "Email must satisfy RFC 5322 & Reacher live SMTP probe",
                        "Phone must satisfy Indian DoT E.164 10-digit mobile spec",
                        "Contact must possess verifiable institutional source URL and text quote"
                    ]
                }
            }
        }


class OpenMetadataIngestionManifest:
    """
    OpenMetadata unified catalog manifest generator.
    Publishes metadata, glossary terms ('Verified_TPO', 'Level_A_Authority'), and ownership.
    """
    @staticmethod
    def create_glossary_term(term: str, definition: str) -> Dict[str, Any]:
        return {
            "name": term,
            "displayName": term.replace("_", " "),
            "description": definition,
            "catalog": "OpenMetadata_Standard"
        }


class MarquezLineageDAG:
    """
    Marquez lineage DAG backend connector.
    Connects run events and dataset versions in a directed acyclic graph.
    """
    @staticmethod
    def build_dag_node(job_name: str, upstream_datasets: List[str], downstream_datasets: List[str]) -> Dict[str, Any]:
        return {
            "job": job_name,
            "inputs": upstream_datasets,
            "outputs": downstream_datasets,
            "lineage_system": "Marquez_OpenLineage_Backend"
        }
