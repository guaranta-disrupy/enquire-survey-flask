"""
Async MongoDB utilities for memory-optimized operations
Provides async wrappers and utilities for efficient database operations
"""

import asyncio
from typing import Dict, List, Optional, AsyncIterator, Any
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo.errors import ConnectionFailure
import os
import logging

logger = logging.getLogger(__name__)

class AsyncMongoManager:
    """Async MongoDB connection manager"""

    def __init__(self):
        self._client: Optional[AsyncIOMotorClient] = None
        self._db: Optional[AsyncIOMotorDatabase] = None

    async def get_client(self) -> AsyncIOMotorClient:
        """Get or create async MongoDB client"""
        if self._client is None:
            mongo_user = os.getenv('MONGODB_USERNAME')
            mongo_pass = self._get_mongo_password()
            mongo_host = os.getenv('MONGODB_URI', '').replace('mongodb://', '')
            mongo_db = os.getenv('MONGODB_DATABASE')

            if not all([mongo_user, mongo_pass, mongo_host, mongo_db]):
                raise EnvironmentError("Missing MongoDB environment variables")

            mongo_uri = f"mongodb://{mongo_user}:{mongo_pass}@{mongo_host}/{mongo_db}?authSource=admin"

            try:
                self._client = AsyncIOMotorClient(
                    mongo_uri,
                    serverSelectionTimeoutMS=5000,
                    connectTimeoutMS=5000,
                    socketTimeoutMS=5000,
                    maxPoolSize=10,  # Limit connection pool size
                    minPoolSize=1
                )
                # Test connection
                await self._client.admin.command('ping')
                logger.info("✅ Async MongoDB connection established")
            except Exception as e:
                logger.error(f"❌ Async MongoDB connection failed: {e}")
                raise

        return self._client

    async def get_database(self) -> AsyncIOMotorDatabase:
        """Get async database instance"""
        if self._db is None:
            client = await self.get_client()
            mongo_db = os.getenv('MONGODB_DATABASE')
            self._db = client[mongo_db]
        return self._db

    def _get_mongo_password(self) -> str:
        """Get MongoDB password from secret or env"""
        mongo_password_secret_path = '/run/secrets/fluent_mongodb_password'
        if os.path.exists(mongo_password_secret_path):
            with open(mongo_password_secret_path, 'r') as secret_file:
                return secret_file.read().strip()
        return os.getenv('MONGODB_PASSWORD', '')

    async def close(self):
        """Close async MongoDB connection"""
        if self._client:
            self._client.close()
            self._client = None
            self._db = None

# Global async manager instance
_async_mongo_manager = AsyncMongoManager()

class AsyncBaseMongoModel:
    """Base class for async MongoDB operations"""
    collection_name = None

    @classmethod
    async def get_collection(cls):
        """Get async collection instance"""
        db = await _async_mongo_manager.get_database()
        return db[cls.collection_name]

    @classmethod
    async def find_stream(
        cls,
        query: dict = None,
        projection: dict = None,
        batch_size: int = 100,
        sort: List[tuple] = None
    ) -> AsyncIterator[Dict]:
        """Stream documents efficiently with async iterator"""
        collection = await cls.get_collection()

        cursor = collection.find(query or {}, projection)

        if sort:
            cursor = cursor.sort(sort)

        cursor = cursor.batch_size(batch_size)

        async for document in cursor:
            yield document

    @classmethod
    async def find_chunked(
        cls,
        query: dict = None,
        projection: dict = None,
        chunk_size: int = 200,
        sort: List[tuple] = None
    ) -> AsyncIterator[List[Dict]]:
        """Find documents in chunks for batch processing"""
        collection = await cls.get_collection()

        cursor = collection.find(query or {}, projection)

        if sort:
            cursor = cursor.sort(sort)

        chunk = []
        async for document in cursor:
            chunk.append(document)

            if len(chunk) >= chunk_size:
                yield chunk
                chunk = []
                # Allow other async operations
                await asyncio.sleep(0)

        # Yield remaining documents
        if chunk:
            yield chunk

    @classmethod
    async def count_documents(cls, query: dict = None) -> int:
        """Count documents matching query"""
        collection = await cls.get_collection()
        return await collection.count_documents(query or {})

    @classmethod
    async def aggregate_stream(
        cls,
        pipeline: List[dict],
        batch_size: int = 100
    ) -> AsyncIterator[Dict]:
        """Stream aggregation results"""
        collection = await cls.get_collection()

        cursor = collection.aggregate(pipeline)
        cursor = cursor.batch_size(batch_size)

        async for document in cursor:
            yield document

    @classmethod
    async def insert_many_batched(
        cls,
        documents: List[dict],
        batch_size: int = 50,
        ordered: bool = False
    ) -> tuple[int, int]:
        """Insert documents in batches"""
        collection = await cls.get_collection()

        successful_inserts = 0
        failed_inserts = 0

        for i in range(0, len(documents), batch_size):
            batch = documents[i:i + batch_size]

            try:
                result = await collection.insert_many(batch, ordered=ordered)
                successful_inserts += len(result.inserted_ids)
            except Exception as e:
                logger.error(f"Batch insert failed: {e}")
                failed_inserts += len(batch)

                # Try individual inserts for failed batch
                for doc in batch:
                    try:
                        await collection.insert_one(doc)
                        successful_inserts += 1
                        failed_inserts -= 1
                    except Exception as individual_error:
                        logger.error(f"Individual insert failed: {individual_error}")

            # Allow other async operations
            await asyncio.sleep(0.001)

        return successful_inserts, failed_inserts

    @classmethod
    async def delete_many_by_query(cls, query: dict) -> int:
        """Delete documents by query"""
        collection = await cls.get_collection()
        result = await collection.delete_many(query)
        return result.deleted_count

class AsyncAnalysisRecord(AsyncBaseMongoModel):
    """Async version of AnalysisRecord"""
    collection_name = 'analysis_records'

    @classmethod
    async def find_by_survey_id_stream(
        cls,
        survey_id: int,
        projection: dict = None,
        batch_size: int = 100
    ) -> AsyncIterator[Dict]:
        """Stream analysis records for a survey ID"""
        async for document in cls.find_stream(
            query={"survey_id": survey_id},
            projection=projection,
            batch_size=batch_size
        ):
            yield document

class AsyncAdvancedRawDataRecord(AsyncBaseMongoModel):
    """Async version of AdvancedRawDataRecord"""
    collection_name = 'advanced_raw_data'

    @classmethod
    async def create_unique_index(cls):
        """Create unique compound index asynchronously"""
        try:
            collection = await cls.get_collection()

            # Check if index already exists
            indexes = await collection.list_indexes().to_list(length=None)
            index_name = "survey_participant_unique"

            for index in indexes:
                if index.get('name') == index_name:
                    logger.info(f"✅ Index '{index_name}' already exists")
                    return True

            # Create unique compound index
            await collection.create_index(
                [("survey_id", 1), ("participant_id", 1)],
                unique=True,
                name=index_name
            )
            logger.info(f"✅ Created unique index '{index_name}'")
            return True

        except Exception as e:
            logger.error(f"Failed to create unique index: {e}")
            return False

    @classmethod
    async def delete_by_survey_id(cls, survey_id: int) -> int:
        """Delete all records for a survey ID"""
        return await cls.delete_many_by_query({"survey_id": survey_id})

    @classmethod
    async def insert_or_update_batch(
        cls,
        records: List[dict],
        batch_size: int = 50
    ) -> tuple[int, int, int]:
        """Insert or update records in batches"""
        collection = await cls.get_collection()

        successful_inserts = 0
        updated_records = 0
        failed_inserts = 0

        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]

            # Try batch upsert operations
            for record in batch:
                try:
                    result = await collection.replace_one(
                        {
                            "survey_id": record["survey_id"],
                            "participant_id": record["participant_id"]
                        },
                        record,
                        upsert=True
                    )

                    if result.upserted_id:
                        successful_inserts += 1
                    elif result.modified_count > 0:
                        updated_records += 1
                    else:
                        failed_inserts += 1

                except Exception as e:
                    logger.error(f"Upsert failed for record {record.get('participant_id')}: {e}")
                    failed_inserts += 1

            # Allow other async operations
            await asyncio.sleep(0.001)

        return successful_inserts, updated_records, failed_inserts

class AsyncRecord(AsyncBaseMongoModel):
    """Async version of Record"""
    collection_name = 'records'  # Assuming this is the collection name

    @classmethod
    async def find_completed_records_stream(
        cls,
        survey_code: str,
        projection: dict = None,
        batch_size: int = 100
    ) -> AsyncIterator[Dict]:
        """Stream completed records for a survey code"""
        query = {
            "survey_code": survey_code,
            "status": "cp",
            "url_data": {"$exists": True, "$ne": None}
        }

        async for document in cls.find_stream(
            query=query,
            projection=projection,
            batch_size=batch_size
        ):
            yield document

# Memory monitoring utilities
class MemoryMonitor:
    """Monitor memory usage during processing"""

    @staticmethod
    def get_memory_info() -> dict:
        """Get current memory usage information"""
        try:
            import psutil
            process = psutil.Process()
            memory_info = process.memory_info()

            return {
                'rss_mb': memory_info.rss / 1024 / 1024,  # Resident Set Size in MB
                'vms_mb': memory_info.vms / 1024 / 1024,  # Virtual Memory Size in MB
                'percent': process.memory_percent(),
                'available_mb': psutil.virtual_memory().available / 1024 / 1024
            }
        except ImportError:
            return {'error': 'psutil not available'}

    @staticmethod
    async def log_memory_usage(prefix: str = ""):
        """Log current memory usage"""
        memory_info = MemoryMonitor.get_memory_info()
        if 'error' not in memory_info:
            logger.info(f"{prefix}Memory: RSS={memory_info['rss_mb']:.1f}MB, "
                       f"VMS={memory_info['vms_mb']:.1f}MB, "
                       f"Usage={memory_info['percent']:.1f}%")

# Utility functions
async def cleanup_mongo_connections():
    """Clean up MongoDB connections"""
    await _async_mongo_manager.close()

async def get_async_mongo_manager() -> AsyncMongoManager:
    """Get the global async MongoDB manager"""
    return _async_mongo_manager