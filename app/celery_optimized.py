# Memory-optimized Celery configuration
from celery import Celery
from celery.signals import setup_logging
import os
import logging

# Read from env vars
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Configure Celery logging with memory optimization
@setup_logging.connect
def config_loggers(*args, **kwargs):
    """Configure logging for Celery workers with memory optimization"""
    root_logger = logging.getLogger()

    # Create formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Configure console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    root_logger.setLevel(logging.INFO)

    # Configure specific loggers
    celery_logger = logging.getLogger('celery')
    celery_logger.setLevel(logging.INFO)

    # Configure task loggers
    task_logger = logging.getLogger('app.tasks.spss_export')
    task_logger.setLevel(logging.INFO)

    # Configure optimized compute task loggers
    compute_logger = logging.getLogger('app.tasks.compute_celery_wrapper')
    compute_logger.setLevel(logging.INFO)

    compute_optimized_logger = logging.getLogger('app.tasks.compute_optimized')
    compute_optimized_logger.setLevel(logging.INFO)

celery_app = Celery(
    "fluent_tasks",
    broker=REDIS_URL,
    backend=REDIS_URL,
    # Only include essential task modules
    include=["app.tasks.compute_celery_wrapper"],  # Focus on optimized tasks only
)

# Memory-optimized Celery configuration
celery_app.conf.update(
    # Serialization
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],

    # Timezone
    timezone="Asia/Manila",
    enable_utc=True,

    # Fix pidbox AttributeError issue
    worker_send_task_events=False,  # Disable task events to fix AttributeError
    task_send_sent_event=False,     # Disable sent events
    worker_disable_rate_limits=True,

    # Memory optimization settings
    worker_max_tasks_per_child=100,  # Restart worker after 100 tasks to prevent memory leaks
    worker_max_memory_per_child=512000,  # 512MB limit per worker process (in KB)
    worker_prefetch_multiplier=1,    # Reduce prefetching to save memory
    task_acks_late=True,            # Acknowledge tasks after completion

    # Result backend optimization
    result_expires=3600,            # Results expire after 1 hour to save memory
    result_persistent=False,        # Don't persist results to disk

    # Connection optimization
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=3,

    # Task routing (optional - route heavy tasks to dedicated workers)
    task_routes={
        'app.tasks.compute_celery_wrapper.compute_raw_data_optimized': {'queue': 'compute_optimized'},
        'app.tasks.compute_celery_wrapper.compute_raw_data_optimized_chunked': {'queue': 'compute_optimized'},
        'app.tasks.compute_celery_wrapper.profile_memory_usage': {'queue': 'profiling'},
        'app.tasks.compute_celery_wrapper.test_optimization_configurations': {'queue': 'testing'},
    },

    # Logging configuration
    worker_log_format='[%(asctime)s: %(levelname)s/%(processName)s] %(message)s',
    worker_task_log_format='[%(asctime)s: %(levelname)s/%(processName)s][%(task_name)s(%(task_id)s)] %(message)s',
    worker_hijack_root_logger=False,

)