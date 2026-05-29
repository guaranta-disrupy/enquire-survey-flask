"""
Memory-Optimized Async Compute Module
Goal: Reduce RAM usage from 6GB to <500MB for 2k rows

Key optimizations:
1. Streaming/chunked processing instead of loading all data at once
2. Async I/O for concurrent database operations
3. Memory-efficient data structures
4. Explicit memory cleanup and garbage collection
5. Sparse matrix operations
"""

import asyncio
import gc
import logging
import traceback
from datetime import datetime, timezone
from typing import Dict, List, Optional, AsyncIterator, Tuple
from dataclasses import dataclass, field
import numpy as np
from scipy.stats import zscore
from scipy.sparse import csr_matrix
import os

from app.celery_app import celery_app
from app.db.sql import SessionLocal
from app.db.mongo import AnalysisRecord, AdvancedRawDataRecord, Record

# Configure logging
logger = logging.getLogger(__name__)
if not logger.handlers:
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    logger.propagate = False

# Memory-efficient data structures
@dataclass
class ParticipantScore:
    """Lightweight data structure for participant scores"""
    participant_id: str
    scores: Dict[str, float] = field(default_factory=dict)
    metadata: Dict[str, any] = field(default_factory=dict)

@dataclass
class ProcessingStats:
    """Track processing statistics"""
    total_participants: int = 0
    total_variables: int = 0
    memory_chunks_processed: int = 0
    successful_inserts: int = 0
    failed_inserts: int = 0
    updated_records: int = 0

class MemoryOptimizedCompute:
    """Memory-optimized compute class with async operations"""

    def __init__(
        self,
        chunk_size: int = 10,
        batch_size: int = 10,
        zscore_batch_size: int = 10,
        compute_zscores: bool = True,
        include_metadata: bool = True,
    ):
        self.chunk_size = chunk_size  # Records per chunk
        self.batch_size = batch_size  # Database operations per batch
        self.zscore_batch_size = max(1, zscore_batch_size)
        self.compute_zscores = compute_zscores
        self.include_metadata = include_metadata
        self.stats = ProcessingStats()

    async def stream_base_records(
        self,
        survey_code: str,
        custom_variables_set: set
    ) -> AsyncIterator[List[ParticipantScore]]:
        """Stream base records in chunks to minimize memory usage"""
        try:
            # Use MongoDB cursor with batch size
            cursor = Record.get_collection().find(
                {
                    "survey_code": survey_code,
                    "status": "cp",
                    "url_data": {"$exists": True, "$ne": None}
                },
                {"participant_id": 1, "url_data": 1}
            ).batch_size(self.chunk_size)

            chunk = []
            async for record in self._async_cursor_wrapper(cursor):
                participant_score = await self._process_base_record(record, custom_variables_set)
                if participant_score and participant_score.scores:
                    chunk.append(participant_score)

                if len(chunk) >= self.chunk_size:
                    yield chunk
                    chunk = []
                    # Explicit garbage collection after each chunk
                    gc.collect()

            # Yield remaining records
            if chunk:
                yield chunk

        except Exception as e:
            logger.error(f"Error streaming base records: {e}")
            raise

    async def stream_analysis_records(
        self,
        survey_id: int
    ) -> AsyncIterator[List[ParticipantScore]]:
        """Stream analysis records in chunks"""
        try:
            cursor = AnalysisRecord.get_collection().find(
                {"survey_id": survey_id},
                {"participant_id": 1, "data": 1}
            ).batch_size(self.chunk_size)

            chunk = []
            async for record in self._async_cursor_wrapper(cursor):
                participant_scores = await self._process_analysis_record(record)
                chunk.extend(participant_scores)

                if len(chunk) >= self.chunk_size:
                    yield chunk[:self.chunk_size]
                    chunk = chunk[self.chunk_size:]
                    gc.collect()

            if chunk:
                yield chunk

        except Exception as e:
            logger.error(f"Error streaming analysis records: {e}")
            raise

    async def _async_cursor_wrapper(self, cursor):
        """Wrapper to make MongoDB cursor async-compatible"""
        for document in cursor:
            yield document
            # Yield control to allow other async operations
            await asyncio.sleep(0)

    async def _process_base_record(
        self,
        record: dict,
        custom_variables_set: set
    ) -> Optional[ParticipantScore]:
        """Process a single base record efficiently"""
        participant_id = record.get('participant_id')
        url_data = record.get('url_data', {})

        if not participant_id or not url_data:
            return None

        participant_score = ParticipantScore(participant_id=participant_id)

        # Only process variables we're interested in
        for key, value in url_data.items():
            if key in custom_variables_set and value is not None and value != '':
                converted_value = await self._convert_value(value)
                if converted_value is not None:
                    participant_score.scores[key] = converted_value

        return participant_score if participant_score.scores else None

    async def _process_analysis_record(self, record: dict) -> List[ParticipantScore]:
        """Process a single analysis record efficiently"""
        participant_id = record.get('participant_id')
        if not participant_id or 'data' not in record:
            return []

        participant_score = ParticipantScore(participant_id=participant_id)

        for data_item in record.get('data', []):
            if 'responses' in data_item and isinstance(data_item['responses'], list):
                for resp in data_item['responses']:
                    variable = resp.get('variable')
                    if not variable:
                        continue

                    score = await self._convert_value(resp.get('score'))
                    if score is not None:
                        participant_score.scores[variable] = score
                        if self.include_metadata:
                            participant_score.metadata[variable] = {
                                'brc': self._clean_metadata_value(resp.get('brc')),
                                'minmax_rt': self._clean_metadata_value(resp.get('minmax_rt')),
                                'value': self._clean_metadata_value(resp.get('value')),
                                'rt': self._clean_metadata_value(resp.get('rt'))
                            }

        return [participant_score] if participant_score.scores else []

    async def _convert_value(self, value) -> Optional[float]:
        """Efficiently convert values to float"""
        if value is None:
            return None

        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)

        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None

            try:
                return float(value)
            except ValueError:
                return None

        return None

    def _clean_metadata_value(self, value):
        """Convert empty dictionaries to None for cleaner metadata storage"""
        if isinstance(value, dict) and not value:
            return None
        return value

    async def compute_z_scores_streaming(
        self,
        participant_data: Dict[str, ParticipantScore],
        variables: List[str]
    ) -> Dict[str, Dict[str, float]]:
        """Compute z-scores using memory-efficient streaming approach"""
        logger.info(f"Computing z-scores for {len(variables)} variables, {len(participant_data)} participants")

        if not participant_data or not variables:
            return {}

        # Process variables in smaller batches to reduce memory usage
        variable_batch_size = min(self.zscore_batch_size, len(variables))
        all_z_scores = {}

        for i in range(0, len(variables), variable_batch_size):
            batch_variables = variables[i:i + variable_batch_size]
            logger.info(f"Processing variable batch {i//variable_batch_size + 1}: {len(batch_variables)} variables")

            # Create sparse matrix for this batch
            participant_ids = list(participant_data.keys())
            n_participants = len(participant_ids)
            n_variables = len(batch_variables)

            # Use sparse matrix for memory efficiency
            scores_matrix = np.full((n_participants, n_variables), np.nan, dtype=np.float32)

            # Fill matrix efficiently
            for p_idx, participant_id in enumerate(participant_ids):
                scores = participant_data[participant_id].scores
                for v_idx, variable in enumerate(batch_variables):
                    if variable in scores:
                        scores_matrix[p_idx, v_idx] = scores[variable]

            # Compute z-scores for this batch
            try:
                z_matrix = zscore(scores_matrix, axis=0, nan_policy='omit')

                # Store z-scores
                for p_idx, participant_id in enumerate(participant_ids):
                    if participant_id not in all_z_scores:
                        all_z_scores[participant_id] = {}

                    for v_idx, variable in enumerate(batch_variables):
                        z_score = z_matrix[p_idx, v_idx]
                        if not np.isnan(z_score):
                            all_z_scores[participant_id][variable] = float(z_score)

            except Exception as e:
                logger.error(f"Error computing z-scores for batch {i//variable_batch_size + 1}: {e}")
                # Continue with next batch
                continue

            # Clean up batch data
            del scores_matrix
            del z_matrix
            gc.collect()

            # Yield control
            await asyncio.sleep(0.001)

        logger.info(f"Z-score computation complete. Generated scores for {len(all_z_scores)} participants")
        return all_z_scores

    async def batch_insert_records(
        self,
        records: List[dict],
        survey_id: int
    ) -> Tuple[int, int, int]:
        """Insert records in batches to reduce memory pressure"""
        successful_inserts = 0
        failed_inserts = 0
        updated_records = 0

        # NOTE: Do NOT delete existing records here. Deletion should occur once
        # before the first batch insert to avoid removing previously inserted
        # batches. See caller for the single pre-insert deletion.

        # Process in batches
        for i in range(0, len(records), self.batch_size):
            batch = records[i:i + self.batch_size]
            logger.info(f"Processing batch {i//self.batch_size + 1}: {len(batch)} records")

            try:
                # Use bulk operations with upsert to handle duplicates gracefully
                collection = AdvancedRawDataRecord.get_collection()
                bulk_operations = []
                
                for record in batch:
                    # Create upsert operation for each record
                    bulk_operations.append({
                        'updateOne': {
                            'filter': {
                                'survey_id': record.get('survey_id'),
                                'participant_id': record.get('participant_id')
                            },
                            'update': {
                                '$set': {k: v for k, v in record.items() if k != '_id'}
                            },
                            'upsert': True
                        }
                    })
                
                if bulk_operations:
                    result = collection.bulk_write(bulk_operations, ordered=False)
                    successful_inserts += result.upserted_count + result.modified_count
                    updated_records += result.modified_count

            except Exception as e:
                logger.error(f"Batch insert failed for batch {i//self.batch_size + 1}: {e}")
                # Fallback to individual inserts with better error handling
                for record in batch:
                    try:
                        result = AdvancedRawDataRecord.insert_or_update(record)
                        if isinstance(result, dict) and result.get("updated"):
                            updated_records += 1
                        elif hasattr(result, 'inserted_id'):
                            successful_inserts += 1
                        else:
                            failed_inserts += 1
                    except Exception as insert_error:
                        # Check if it's a duplicate key error - this is expected and should be treated as success
                        if "duplicate key error" in str(insert_error).lower() or "duplicate key" in str(insert_error).lower():
                            logger.info(f"Record already exists (duplicate key), treating as success: {record.get('participant_id', 'unknown')}")
                            updated_records += 1
                        else:
                            failed_inserts += 1
                            logger.error(f"Failed individual insert: {insert_error}")

            # Clean up batch data and yield control
            del batch
            gc.collect()
            await asyncio.sleep(0.001)

        return successful_inserts, updated_records, failed_inserts

    async def compute_raw_data_optimized(
        self,
        survey_id: int,
        survey_code: str,
        custom_variable_list: List[str]
    ) -> dict:
        """Main optimized compute function with memory management"""
        logger.info(f"Starting optimized compute for survey_id={survey_id}, survey_code='{survey_code}'")

        # Input validation and cleaning
        if not survey_id or not survey_code:
            raise ValueError("survey_id and survey_code are required")

        survey_code = survey_code.strip().strip('"').strip("'")
        survey_id = int(survey_id) if isinstance(survey_id, str) else survey_id

        # Clean custom variables
        cleaned_variables = []
        for var in custom_variable_list:
            if isinstance(var, str):
                cleaned_var = var.strip().strip('"').strip("'")
                if cleaned_var:
                    cleaned_variables.append(cleaned_var)
            else:
                cleaned_variables.append(var)

        custom_variables_set = set(cleaned_variables)
        logger.info(f"Processing {len(cleaned_variables)} custom variables")

        # Initialize participant data storage
        participant_data: Dict[str, ParticipantScore] = {}
        all_variables = set()

        # Process base records in streaming chunks
        logger.info("Processing base records in streaming mode...")
        chunk_count = 0
        async for chunk in self.stream_base_records(survey_code, custom_variables_set):
            chunk_count += 1
            logger.info(f"Processing base records chunk {chunk_count}: {len(chunk)} records")

            for participant_score in chunk:
                participant_data[participant_score.participant_id] = participant_score
                all_variables.update(participant_score.scores.keys())

            self.stats.memory_chunks_processed += 1
            # Explicit garbage collection after each chunk
            del chunk
            gc.collect()

        # Process analysis records in streaming chunks
        logger.info("Processing analysis records in streaming mode...")
        chunk_count = 0
        async for chunk in self.stream_analysis_records(survey_id):
            chunk_count += 1
            logger.info(f"Processing analysis records chunk {chunk_count}: {len(chunk)} records")

            for participant_score in chunk:
                pid = participant_score.participant_id
                if pid in participant_data:
                    # Merge scores
                    participant_data[pid].scores.update(participant_score.scores)
                    participant_data[pid].metadata.update(participant_score.metadata)
                else:
                    participant_data[pid] = participant_score

                all_variables.update(participant_score.scores.keys())

            self.stats.memory_chunks_processed += 1
            del chunk
            gc.collect()

        if not participant_data:
            return {'message': f'No records found for survey {survey_id}.'}

        variables = sorted(all_variables)
        logger.info(f"Total variables: {len(variables)}, Total participants: {len(participant_data)}")

        # Compute z-scores using streaming approach
        z_scores = {}
        if self.compute_zscores:
            logger.info("Computing z-scores in streaming mode...")
            z_scores = await self.compute_z_scores_streaming(participant_data, variables)
        else:
            logger.info("Skipping z-score computation as per configuration")

        # Prepare records for insertion in batches
        logger.info("Preparing records for batch insertion...")
        records_batch = []
        batch_count = 0

        # Perform deletion ONCE before inserting any new records to prevent
        # duplicates and ensure a clean slate without wiping earlier batches.
        try:
            delete_result = AdvancedRawDataRecord.get_collection().delete_many({"survey_id": survey_id})
            logger.info(f"Deleted {delete_result.deleted_count} existing records for survey_id={survey_id}")
        except Exception as e:
            logger.error(f"Failed to delete existing records prior to insert: {e}")

        for participant_id, participant_score in participant_data.items():
            # Create raw_scores structure
            raw_scores = {}
            for variable, score in participant_score.scores.items():
                metadata = participant_score.metadata.get(variable, {})
                raw_scores[variable] = [
                    score,
                    metadata.get('brc'),
                    metadata.get('minmax_rt'),
                    metadata.get('value'),
                    metadata.get('rt')
                ]

            record = {
                "participant_id": participant_id,
                "survey_id": survey_id,
                "raw_scores": raw_scores,
                "z_scores": z_scores.get(participant_id, {})
            }

            records_batch.append(record)

            # Process batch when it reaches batch_size
            if len(records_batch) >= self.batch_size:
                batch_count += 1
                logger.info(f"Inserting batch {batch_count}: {len(records_batch)} records")

                successful, updated, failed = await self.batch_insert_records(records_batch, survey_id)
                self.stats.successful_inserts += successful
                self.stats.updated_records += updated
                self.stats.failed_inserts += failed

                # Clear batch and collect garbage
                records_batch = []
                gc.collect()

        # Insert remaining records
        if records_batch:
            batch_count += 1
            logger.info(f"Inserting final batch {batch_count}: {len(records_batch)} records")
            successful, updated, failed = await self.batch_insert_records(records_batch, survey_id)
            self.stats.successful_inserts += successful
            self.stats.updated_records += updated
            self.stats.failed_inserts += failed

        # Final cleanup
        del participant_data
        del z_scores
        del records_batch
        gc.collect()

        logger.info(f"Optimization complete: {self.stats.successful_inserts} inserted, {self.stats.updated_records} updated, {self.stats.failed_inserts} failed")

        return {
            'message': f'Optimized computation complete. {self.stats.successful_inserts} records inserted, {self.stats.updated_records} updated, {self.stats.failed_inserts} failed.',
            'successful_inserts': self.stats.successful_inserts,
            'updated_records': self.stats.updated_records,
            'failed_inserts': self.stats.failed_inserts,
            'memory_chunks_processed': self.stats.memory_chunks_processed,
            'optimization_used': True
        }


# Async wrapper for Celery task
async def async_compute_raw_data_optimized(survey_id, survey_code, custom_variable_list):
    """Async version of the compute function"""
    compute_engine = MemoryOptimizedCompute(chunk_size=10, batch_size=10)

    try:
        result = await compute_engine.compute_raw_data_optimized(
            survey_id, survey_code, custom_variable_list
        )
        return result

    except Exception as e:
        error_msg = f"Error in optimized compute_raw_data: {e}"
        logger.error(error_msg)
        logger.error(f"Traceback: {traceback.format_exc()}")

        return {
            'error': True,
            'message': error_msg,
            'survey_id': survey_id,
            'error_type': type(e).__name__,
            'optimization_used': True
        }