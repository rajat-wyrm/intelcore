"""
intelcore.fabric
~~~~~~~~~~~~~~~~
Unified Data Engineering, Ingestion, Compute, Quality, Knowledge Graph,
Neural Retrieval, Document Processing, Streaming, and Governance Fabric.
"""

from intelcore.fabric.ingestion_fabric import (
    DLTIngestionEngine,
    SteampipeAdapter,
    SingerTapBridge,
    SlingFastTransfer,
    PyAirbyteConnector
)

from intelcore.fabric.compute_fabric import (
    PolarsComputePipeline,
    ArrowColumnarBridge,
    DuckDBOLAPFabric,
    DaftComputeAdapter
)

from intelcore.fabric.quality_fabric import (
    OpenRefineClustering,
    PanderaContracts,
    SodaQualityAuditor
)

from intelcore.fabric.knowledge_fabric import (
    InstitutionalOntology,
    KnowledgeGraphEngine
)

from intelcore.fabric.retrieval_fabric import (
    ColBERTLateInteraction,
    FastVectorIndex,
    ReciprocalRankFusion
)

from intelcore.fabric.document_fabric import (
    MarkItDownParser,
    StructuralTableExtractor
)

from intelcore.fabric.streaming_fabric import (
    ContentDriftDetector,
    StatefulStreamProcessor,
    SlidingWindowAggregator
)

from intelcore.fabric.governance_fabric import (
    OpenLineageTracker,
    DataHubProvenanceModel
)

__all__ = [
    "DLTIngestionEngine",
    "SteampipeAdapter",
    "SingerTapBridge",
    "SlingFastTransfer",
    "PyAirbyteConnector",
    "PolarsComputePipeline",
    "ArrowColumnarBridge",
    "DuckDBOLAPFabric",
    "DaftComputeAdapter",
    "OpenRefineClustering",
    "PanderaContracts",
    "SodaQualityAuditor",
    "InstitutionalOntology",
    "KnowledgeGraphEngine",
    "ColBERTLateInteraction",
    "FastVectorIndex",
    "ReciprocalRankFusion",
    "MarkItDownParser",
    "StructuralTableExtractor",
    "ContentDriftDetector",
    "StatefulStreamProcessor",
    "SlidingWindowAggregator",
    "OpenLineageTracker",
    "DataHubProvenanceModel"
]
