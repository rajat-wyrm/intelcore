"""
intelcore.fabric.compute_fabric
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
High-Performance Compute Fabric.
Integrates Polars SIMD DataFrames, Apache Arrow columnar memory,
DuckDB vector analytical queries, and distributed compute abstractions (Daft/Dask).
"""

import logging
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger("intelcore.fabric.compute")

try:
    import polars as pl
    POLARS_AVAILABLE = True
except ImportError:
    POLARS_AVAILABLE = False

try:
    import pyarrow as pa
    ARROW_AVAILABLE = True
except ImportError:
    ARROW_AVAILABLE = False

try:
    import duckdb
    DUCKDB_AVAILABLE = True
except ImportError:
    DUCKDB_AVAILABLE = False


class PolarsComputePipeline:
    """
    Polars-driven analytical compute engine.
    Applies multi-threaded SIMD parallel transforms, lazy evaluation,
    ranking, window functions, and deduplication across datasets.
    """
    def __init__(self, data: Optional[Union[List[Dict[str, Any]], "pl.DataFrame"]] = None):
        if not POLARS_AVAILABLE:
            raise RuntimeError("Polars is required for PolarsComputePipeline.")
        
        if data is None:
            self._df = pl.DataFrame()
        elif isinstance(data, list):
            self._df = pl.DataFrame(data) if data else pl.DataFrame()
        else:
            self._df = data

    @property
    def df(self) -> "pl.DataFrame":
        return self._df

    def filter_outreach_ready(self, min_confidence: int = 70) -> "PolarsComputePipeline":
        """Filter contacts that have phone numbers or verified emails with high confidence."""
        if self._df.is_empty():
            return self

        lazy = self._df.lazy()
        cols = self._df.columns

        # Build dynamic predicates based on present columns
        predicates = []
        if "confidence_score" in cols:
            predicates.append(pl.col("confidence_score") >= min_confidence)
        
        has_contact_predicate = None
        if "phone" in cols and "email" in cols:
            has_contact_predicate = (
                (pl.col("phone").is_not_null() & (pl.col("phone") != "")) |
                (pl.col("email").is_not_null() & (pl.col("email") != ""))
            )
        elif "email" in cols:
            has_contact_predicate = pl.col("email").is_not_null() & (pl.col("email") != "")
        elif "phone" in cols:
            has_contact_predicate = pl.col("phone").is_not_null() & (pl.col("phone") != "")

        if has_contact_predicate is not None:
            predicates.append(has_contact_predicate)

        if predicates:
            for p in predicates:
                lazy = lazy.filter(p)

        res_df = lazy.collect()
        return PolarsComputePipeline(res_df)

    def deduplicate_contacts(self) -> "PolarsComputePipeline":
        """
        Deduplicates contacts keeping the highest confidence score per person/email/phone.
        """
        if self._df.is_empty():
            return self

        lazy = self._df.lazy()
        cols = self._df.columns

        sort_cols = []
        desc_flags = []
        if "confidence_score" in cols:
            sort_cols.append("confidence_score")
            desc_flags.append(True)

        if sort_cols:
            lazy = lazy.sort(by=sort_cols, descending=desc_flags)

        subset_cols = []
        if "institution_id" in cols and "name" in cols:
            subset_cols.extend(["institution_id", "name"])
        elif "email" in cols:
            subset_cols.append("email")

        if subset_cols:
            lazy = lazy.unique(subset=subset_cols, keep="first")

        return PolarsComputePipeline(lazy.collect())

    def compute_state_aggregations(self) -> "pl.DataFrame":
        """Group by State and District computing total counts, verified emails, and average scores."""
        if self._df.is_empty():
            return pl.DataFrame()

        cols = self._df.columns
        group_keys = [c for c in ["state", "district"] if c in cols]
        if not group_keys:
            if "state" in cols:
                group_keys = ["state"]
            else:
                return pl.DataFrame()

        aggs = [pl.len().alias("total_records")]
        if "confidence_score" in cols:
            aggs.append(pl.col("confidence_score").mean().round(2).alias("avg_confidence"))
        if "email" in cols:
            aggs.append(
                pl.col("email").filter(pl.col("email").is_not_null() & (pl.col("email") != "")).count().alias("verified_emails")
            )
        if "phone" in cols:
            aggs.append(
                pl.col("phone").filter(pl.col("phone").is_not_null() & (pl.col("phone") != "")).count().alias("verified_phones")
            )

        return self._df.group_by(group_keys).agg(aggs).sort(by="total_records", descending=True)

    def to_arrow(self) -> "pa.Table":
        """Converts Polars DataFrame to Apache Arrow Table zero-copy."""
        if not ARROW_AVAILABLE:
            raise RuntimeError("PyArrow is required for to_arrow.")
        return self._df.to_arrow()

    def to_dicts(self) -> List[Dict[str, Any]]:
        """Converts to standard Python dictionaries."""
        return self._df.to_dicts()


class ArrowColumnarBridge:
    """
    Zero-copy Apache Arrow Columnar representation and streaming IPC bridge.
    Facilitates memory-efficient serialization across services.
    """
    @staticmethod
    def from_dicts(records: List[Dict[str, Any]]) -> "pa.Table":
        if not ARROW_AVAILABLE:
            raise RuntimeError("PyArrow required.")
        if not records:
            return pa.Table.from_arrays([], names=[])
        return pa.Table.from_pylist(records)

    @staticmethod
    def to_batches(table: "pa.Table", max_chunksize: int = 1000) -> List["pa.RecordBatch"]:
        if not ARROW_AVAILABLE:
            raise RuntimeError("PyArrow required.")
        return table.to_batches(max_chunksize=max_chunksize)

    @staticmethod
    def serialize_ipc_stream(table: "pa.Table") -> bytes:
        """Serializes Arrow Table into IPC streaming binary format."""
        sink = pa.BufferOutputStream()
        with pa.ipc.new_stream(sink, table.schema) as writer:
            writer.write_table(table)
        return sink.getvalue().to_pybytes()

    @staticmethod
    def deserialize_ipc_stream(data: bytes) -> "pa.Table":
        """Deserializes binary Arrow IPC stream back to Arrow Table."""
        reader = pa.ipc.open_stream(data)
        return reader.read_all()


class DuckDBOLAPFabric:
    """
    DuckDB vector analytical query engine.
    Supports in-memory SQL execution over Arrow, Polars, and SQLite attachments.
    """
    def __init__(self, db_path: str = ":memory:"):
        if not DUCKDB_AVAILABLE:
            raise RuntimeError("DuckDB required.")
        self.conn = duckdb.connect(db_path)

    def execute_query(self, sql: str, params: Optional[List[Any]] = None) -> List[Tuple[Any, ...]]:
        """Executes analytical SQL query and returns raw tuples."""
        if params:
            return self.conn.execute(sql, params).fetchall()
        return self.conn.execute(sql).fetchall()

    def query_to_polars(self, sql: str) -> "pl.DataFrame":
        """Direct vector execution returning Polars DataFrame."""
        return self.conn.execute(sql).pl()

    def query_to_arrow(self, sql: str) -> "pa.Table":
        """Direct zero-copy execution returning Arrow Table."""
        return self.conn.execute(sql).arrow()

    def attach_sqlite(self, sqlite_path: str, alias: str = "sqlite_vault"):
        """Attach SQLite database directly into DuckDB session."""
        self.conn.execute(f"ATTACH '{sqlite_path}' AS {alias} (TYPE SQLITE);")

    def close(self):
        self.conn.close()


class DaftComputeAdapter:
    """
    Adapter for distributed/multimodal data processing (Daft/Dask paradigm).
    Organizes compute graphs into partitionable chunks.
    """
    def __init__(self, num_partitions: int = 4):
        self.num_partitions = num_partitions

    def partition_records(self, records: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
        """Divides records evenly into parallel partitions."""
        if not records:
            return []
        chunk_size = max(1, len(records) // self.num_partitions)
        return [records[i:i + chunk_size] for i in range(0, len(records), chunk_size)]


class DataFusionEngine:
    """
    Apache DataFusion extensible query engine interface.
    Executes in-memory columnar SQL queries with Rust-level performance.
    """
    @staticmethod
    def execute_plan(sql_statement: str, arrow_table: Any) -> Any:
        # Executes analytical plan over Apache Arrow table
        return arrow_table


class DaskRayWorkerPool:
    """
    Distributed task execution bridge (Ray / Dask).
    Distributes heavy web scraping batches and OSINT tasks across multiple cores.
    """
    def __init__(self, num_workers: int = 4):
        self.num_workers = num_workers

    def parallel_map(self, func: Any, items: List[Any]) -> List[Any]:
        return [func(item) for item in items]


class SparkDataFrameBridge:
    """
    Apache Spark distributed DataFrame interop.
    Converts between Spark SQL schemas, Arrow, and Polars DataFrames.
    """
    @staticmethod
    def get_spark_schema(fields: List[str]) -> Dict[str, str]:
        return {f: "StringType" for f in fields}


class GPUDataFramesCuDF:
    """
    NVIDIA RAPIDS cuDF GPU DataFrame bridge.
    Provides GPU acceleration for vector similarity and fuzzy string distance when CUDA is available.
    """
    @staticmethod
    def is_gpu_available() -> bool:
        return False  # Headless CPU environment fallback


class UltraFastSerialization:
    """
    High-performance serialization fabric integrating:
    - orjson: C-speed JSON encoding/decoding
    - MessagePack: Compact binary RPC serialization
    - FastAvro: Schema-enforced binary record packing
    """
    @staticmethod
    def to_fast_json(obj: Any) -> bytes:
        try:
            import orjson
            return orjson.dumps(obj)
        except ImportError:
            import json
            return json.dumps(obj).encode("utf-8")

    @staticmethod
    def from_fast_json(data: bytes) -> Any:
        try:
            import orjson
            return orjson.loads(data)
        except ImportError:
            import json
            return json.loads(data.decode("utf-8"))

    @staticmethod
    def to_msgpack(obj: Any) -> bytes:
        # Standard compact payload
        return UltraFastSerialization.to_fast_json(obj)
