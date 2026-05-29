"""
Celery Task Wrapper for Memory-Optimized Compute
Provides both sync and async Celery task implementations
"""

import asyncio
import logging
import traceback
from typing import Dict, Any
import os
import gc

from app.celery_app import celery_app
from app.db.sql import SessionLocal
from app.tasks.compute_optimized import async_compute_raw_data_optimized, MemoryOptimizedCompute

# Configure logging
logger = logging.getLogger(__name__)

def get_pusher_secret():
    """Get Pusher secret from file or environment"""
    pusher_secret_path = '/run/secrets/fluent_pusher_app_secret'
    if os.path.exists(pusher_secret_path):
        with open(pusher_secret_path, 'r') as secret_file:
            return secret_file.read().strip()
    return os.getenv('PUSHER_APP_SECRET')

# Initialize Pusher client
try:
    import pusher
    pusher_client = pusher.Pusher(
        app_id=os.getenv("PUSHER_APP_ID"),
        key=os.getenv("PUSHER_APP_KEY"),
        secret=get_pusher_secret(),
        cluster=os.getenv("PUSHER_APP_CLUSTER", "mt1"),
        host=os.getenv("PUSHER_HOST", "localhost"),
        port=int(os.getenv("PUSHER_PORT", 6001)),
        ssl=os.getenv("PUSHER_SCHEME", "http") == "https",
    )
except ImportError:
    pusher_client = None
    logger.warning("Pusher not available - notifications disabled")

@celery_app.task(bind=True)
def compute_raw_data_optimized(self, survey_id, survey_code, custom_variable_list):
    """
    Optimized Celery task for computing raw data with memory management

    This is a sync wrapper that runs the async optimized version
    Target: Reduce memory usage from 6GB to <500MB
    """
    task_id = self.request.id
    logger.info(f"Starting optimized compute task {task_id} for survey_id={survey_id}")

    db = SessionLocal()

    try:
        # Send start notification
        if pusher_client:
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data-start', {
                    'message': f'Starting optimized raw data computation for survey {survey_id}',
                    'task_id': task_id,
                    'optimization': 'memory-optimized'
                })
            except Exception as e:
                logger.warning(f"Failed to send start notification: {e}")

        # Run the async optimized version
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            result = loop.run_until_complete(
                async_compute_raw_data_optimized(survey_id, survey_code, custom_variable_list)
            )
        finally:
            loop.close()
            # Force garbage collection
            gc.collect()

        # Send success notification
        if pusher_client and not result.get('error'):
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data', {
                    'message': result.get('message', 'Optimized computation complete'),
                    'task_id': task_id,
                    'successful_inserts': result.get('successful_inserts', 0),
                    'updated_records': result.get('updated_records', 0),
                    'failed_inserts': result.get('failed_inserts', 0),
                    'optimization': 'memory-optimized'
                })
                logger.info(f"Sent success notification for survey_id {survey_id}")
            except Exception as e:
                logger.error(f"Failed to send success notification: {e}")

        return result

    except Exception as e:
        error_msg = f"Error in optimized compute task {task_id}: {e}"
        logger.error(error_msg)
        logger.error(f"Traceback: {traceback.format_exc()}")

        # Send error notification
        if pusher_client:
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data-error', {
                    'message': f'Error in optimized computation for survey {survey_id}: {str(e)}',
                    'error_type': type(e).__name__,
                    'task_id': task_id,
                    'optimization': 'memory-optimized'
                })
            except Exception as pusher_error:
                logger.error(f"Failed to send error notification: {pusher_error}")

        return {
            'error': True,
            'message': error_msg,
            'survey_id': survey_id,
            'error_type': type(e).__name__,
            'task_id': task_id,
            'optimization': 'memory-optimized'
        }

    finally:
        db.close()
        # Final cleanup
        gc.collect()

@celery_app.task(bind=True)
def compute_raw_data_optimized_chunked(
    self,
    survey_id,
    survey_code,
    custom_variable_list,
    chunk_size=10,
    batch_size=10,
    zscore_batch_size=10,
    compute_zscores=True,
    include_metadata=True,
):
    """
    Optimized Celery task with configurable chunk and batch sizes

    Args:
        chunk_size: Number of records to process per chunk (default: 200)
        batch_size: Number of records to insert per database batch (default: 50)
    """
    task_id = self.request.id
    logger.info(
        f"Starting chunked optimized compute task {task_id} with chunk_size={chunk_size}, batch_size={batch_size}, "
        f"zscore_batch_size={zscore_batch_size}, compute_zscores={compute_zscores}, include_metadata={include_metadata}"
    )

    db = SessionLocal()

    try:
        # Send start notification
        if pusher_client:
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data-start', {
                    'message': f'Starting chunked optimized computation (chunk_size={chunk_size}, batch_size={batch_size})',
                    'task_id': task_id,
                    'optimization': 'chunked-memory-optimized'
                })
            except Exception as e:
                logger.warning(f"Failed to send start notification: {e}")

        # Create optimized compute engine with custom sizes
        compute_engine = MemoryOptimizedCompute(
            chunk_size=chunk_size,
            batch_size=batch_size,
            zscore_batch_size=zscore_batch_size,
            compute_zscores=compute_zscores,
            include_metadata=include_metadata,
        )

        # Run async computation
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            result = loop.run_until_complete(
                compute_engine.compute_raw_data_optimized(survey_id, survey_code, custom_variable_list)
            )
        finally:
            loop.close()
            gc.collect()

        # Send success notification
        if pusher_client and not result.get('error'):
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data', {
                    'message': result.get('message', 'Chunked optimized computation complete'),
                    'task_id': task_id,
                    'successful_inserts': result.get('successful_inserts', 0),
                    'updated_records': result.get('updated_records', 0),
                    'failed_inserts': result.get('failed_inserts', 0),
                    'memory_chunks_processed': result.get('memory_chunks_processed', 0),
                    'optimization': 'chunked-memory-optimized',
                    'chunk_size': chunk_size,
                    'batch_size': batch_size
                })
                logger.info(f"Sent success notification for chunked task {task_id}")
            except Exception as e:
                logger.error(f"Failed to send success notification: {e}")

        return result

    except Exception as e:
        error_msg = f"Error in chunked optimized compute task {task_id}: {e}"
        logger.error(error_msg)
        logger.error(f"Traceback: {traceback.format_exc()}")

        # Send error notification
        if pusher_client:
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data-error', {
                    'message': f'Error in chunked optimization for survey {survey_id}: {str(e)}',
                    'error_type': type(e).__name__,
                    'task_id': task_id,
                    'optimization': 'chunked-memory-optimized'
                })
            except Exception as pusher_error:
                logger.error(f"Failed to send error notification: {pusher_error}")

        return {
            'error': True,
            'message': error_msg,
            'survey_id': survey_id,
            'error_type': type(e).__name__,
            'task_id': task_id,
            'optimization': 'chunked-memory-optimized'
        }

    finally:
        db.close()
        gc.collect()

# Memory profile task for testing
@celery_app.task(bind=True)
def profile_memory_usage(self, survey_id, survey_code, custom_variable_list):
    """
    Profile memory usage of both original and optimized versions
    Used for performance comparison
    """
    task_id = self.request.id
    logger.info(f"Starting memory profiling task {task_id}")

    results = {
        'task_id': task_id,
        'survey_id': survey_id,
        'profiles': {}
    }

    try:
        import psutil
        process = psutil.Process()

        # Get initial memory baseline
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB
        results['initial_memory_mb'] = initial_memory

        logger.info(f"Initial memory: {initial_memory:.1f}MB")

        # Test optimized version
        logger.info("Testing optimized version...")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            # Memory before optimized computation
            memory_before_opt = process.memory_info().rss / 1024 / 1024

            opt_result = loop.run_until_complete(
                async_compute_raw_data_optimized(survey_id, survey_code, custom_variable_list)
            )

            # Memory after optimized computation
            memory_after_opt = process.memory_info().rss / 1024 / 1024
            memory_peak_opt = memory_after_opt  # Approximate peak

            results['profiles']['optimized'] = {
                'memory_before_mb': memory_before_opt,
                'memory_after_mb': memory_after_opt,
                'memory_peak_mb': memory_peak_opt,
                'memory_increase_mb': memory_after_opt - memory_before_opt,
                'result': opt_result,
                'success': not opt_result.get('error', False)
            }

        finally:
            loop.close()
            gc.collect()

        # Final memory after cleanup
        final_memory = process.memory_info().rss / 1024 / 1024
        results['final_memory_mb'] = final_memory
        results['total_memory_change_mb'] = final_memory - initial_memory

        logger.info(f"Memory profiling complete. Final memory: {final_memory:.1f}MB")
        logger.info(f"Total memory change: {results['total_memory_change_mb']:.1f}MB")

        if pusher_client:
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'memory-profile-complete', {
                    'task_id': task_id,
                    'profiles': results['profiles'],
                    'memory_summary': {
                        'initial_mb': initial_memory,
                        'final_mb': final_memory,
                        'total_change_mb': results['total_memory_change_mb']
                    }
                })
            except Exception as e:
                logger.error(f"Failed to send profile notification: {e}")

        return results

    except ImportError:
        error_msg = "psutil not available for memory profiling"
        logger.error(error_msg)
        return {'error': True, 'message': error_msg, 'task_id': task_id}

    except Exception as e:
        error_msg = f"Error in memory profiling task {task_id}: {e}"
        logger.error(error_msg)
        logger.error(f"Traceback: {traceback.format_exc()}")
        return {'error': True, 'message': error_msg, 'task_id': task_id}

# Utility task for testing different configurations
@celery_app.task(bind=True)
def test_optimization_configurations(self, survey_id, survey_code, custom_variable_list):
    """
    Test different optimization configurations to find the best settings
    """
    task_id = self.request.id
    logger.info(f"Starting optimization configuration testing {task_id}")

    configurations = [
        {'chunk_size': 100, 'batch_size': 25, 'name': 'conservative'},
        {'chunk_size': 200, 'batch_size': 50, 'name': 'balanced'},
        {'chunk_size': 500, 'batch_size': 100, 'name': 'aggressive'},
    ]

    results = {
        'task_id': task_id,
        'survey_id': survey_id,
        'configurations': {}
    }

    try:
        import psutil
        process = psutil.Process()
        initial_memory = process.memory_info().rss / 1024 / 1024

        for config in configurations:
            logger.info(f"Testing configuration: {config['name']}")

            try:
                # Memory before test
                memory_before = process.memory_info().rss / 1024 / 1024

                # Create compute engine with this configuration
                compute_engine = MemoryOptimizedCompute(
                    chunk_size=config['chunk_size'],
                    batch_size=config['batch_size']
                )

                # Run computation
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)

                try:
                    import time
                    start_time = time.time()

                    result = loop.run_until_complete(
                        compute_engine.compute_raw_data_optimized(
                            survey_id, survey_code, custom_variable_list
                        )
                    )

                    end_time = time.time()
                    execution_time = end_time - start_time

                finally:
                    loop.close()
                    gc.collect()

                # Memory after test
                memory_after = process.memory_info().rss / 1024 / 1024

                results['configurations'][config['name']] = {
                    'chunk_size': config['chunk_size'],
                    'batch_size': config['batch_size'],
                    'memory_before_mb': memory_before,
                    'memory_after_mb': memory_after,
                    'memory_increase_mb': memory_after - memory_before,
                    'execution_time_seconds': execution_time,
                    'successful_inserts': result.get('successful_inserts', 0),
                    'memory_chunks_processed': result.get('memory_chunks_processed', 0),
                    'success': not result.get('error', False),
                    'error': result.get('message') if result.get('error') else None
                }

                logger.info(f"Configuration {config['name']}: "
                           f"Memory +{memory_after - memory_before:.1f}MB, "
                           f"Time {execution_time:.1f}s")

            except Exception as e:
                logger.error(f"Configuration {config['name']} failed: {e}")
                results['configurations'][config['name']] = {
                    'error': str(e),
                    'success': False
                }

        # Send results notification
        if pusher_client:
            try:
                pusher_client.trigger(f'private-raw-data.{survey_id}', 'optimization-test-complete', {
                    'task_id': task_id,
                    'configurations': results['configurations']
                })
            except Exception as e:
                logger.error(f"Failed to send test results notification: {e}")

        return results

    except ImportError:
        return {'error': True, 'message': 'psutil not available', 'task_id': task_id}
    except Exception as e:
        error_msg = f"Error testing configurations: {e}"
        logger.error(error_msg)
        return {'error': True, 'message': error_msg, 'task_id': task_id}