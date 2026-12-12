"""
intelcore.storage
~~~~~~~~~~~~~~~~~
Multi-Model Vault, DuckDB OLAP, PostgreSQL pgvector, and Parquet Storage.
"""

from intelcore.storage.duckdb_engine import DuckDbAnalyticsEngine
from intelcore.storage.sqlite_vault import SqliteVault
from intelcore.storage.postgres_schema import PostgresSchemaManager
from intelcore.storage.queue_broker import MemoryQueueBroker
from intelcore.storage.vector_columnar_vault import (
    QdrantMilvusVectorStore,
    ClickHouseColumnarEngine,
    ParquetPartitionManager
)

DuckDBEngine = DuckDbAnalyticsEngine
SQLiteVault = SqliteVault
PostgreSQLSchema = PostgresSchemaManager
RedisQueueBroker = MemoryQueueBroker

__all__ = [
    "DuckDbAnalyticsEngine",
    "DuckDBEngine",
    "SqliteVault",
    "SQLiteVault",
    "PostgresSchemaManager",
    "PostgreSQLSchema",
    "MemoryQueueBroker",
    "RedisQueueBroker",
    "QdrantMilvusVectorStore",
    "ClickHouseColumnarEngine",
    "ParquetPartitionManager"
]
