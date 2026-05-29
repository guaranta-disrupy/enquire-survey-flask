# fluent-flask/app/celery_app.py
from celery import Celery
from celery.signals import setup_logging
import os
import logging

# Read from env vars
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")  # fallback for local testing

# Configure Celery logging
@setup_logging.connect
def config_loggers(*args, **kwargs):
    """Configure logging for Celery workers"""
    # Get the root logger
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
    include=[
        "app.tasks.compute",
        "app.tasks.spss_export",
        "app.tasks.compute_celery_wrapper",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Manila",
    enable_utc=True,
    # Logging configuration
    worker_log_format='[%(asctime)s: %(levelname)s/%(processName)s] %(message)s',
    worker_task_log_format='[%(asctime)s: %(levelname)s/%(processName)s][%(task_name)s(%(task_id)s)] %(message)s',
    worker_hijack_root_logger=False,  # Don't hijack root logger
)
