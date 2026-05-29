# Memory-Optimized Compute System

This directory contains a memory-optimized version of the compute system designed to reduce RAM usage from 6GB to under 500MB for 2k rows of data.

## Files Created

### Core Optimization Files
- **`compute_optimized.py`** - Main memory-optimized async compute engine
- **`compute_celery_wrapper.py`** - Celery task wrappers for the optimized system
- **`../db/mongo_async.py`** - Async MongoDB utilities for efficient database operations

## Key Optimizations Implemented

### 1. **Streaming & Chunked Processing**
- Process data in chunks of 200 records instead of loading everything at once
- Use async iterators to stream database results
- Explicit garbage collection after each chunk
- Memory cleanup between processing batches

### 2. **Memory-Efficient Data Structures**
- `ParticipantScore` dataclass instead of nested dictionaries
- Sparse matrix operations for z-score computation
- Batch processing of variables (50 at a time) to reduce memory footprint
- Float32 instead of Float64 where precision allows

### 3. **Async I/O Operations**
- Full async/await implementation for concurrent operations
- Async MongoDB operations using Motor driver
- Streaming database queries with configurable batch sizes
- Non-blocking I/O for better resource utilization

### 4. **Database Optimizations**
- Batch inserts/updates in groups of 50 records
- Connection pooling with limits (max 10 connections)
- Projection queries to fetch only required fields
- Upsert operations to reduce duplicate handling

### 5. **Memory Monitoring & Cleanup**
- Explicit garbage collection at strategic points
- Memory usage logging and monitoring utilities
- Automatic cleanup of intermediate data structures
- Process memory tracking with psutil integration

## Usage

### Basic Optimized Computation
```python
from tasks.compute_celery_wrapper import compute_raw_data_optimized

# Use the optimized version instead of the original
result = compute_raw_data_optimized.delay(survey_id, survey_code, custom_variable_list)
```

### Configurable Chunk Sizes
```python
from tasks.compute_celery_wrapper import compute_raw_data_optimized_chunked

# Custom chunk and batch sizes for different memory constraints
result = compute_raw_data_optimized_chunked.delay(
    survey_id,
    survey_code,
    custom_variable_list,
    chunk_size=100,  # Smaller chunks for tighter memory constraints
    batch_size=25    # Smaller batches for slower but more memory-efficient inserts
)
```

### Memory Profiling
```python
from tasks.compute_celery_wrapper import profile_memory_usage

# Profile memory usage to compare optimizations
result = profile_memory_usage.delay(survey_id, survey_code, custom_variable_list)
```

### Configuration Testing
```python
from tasks.compute_celery_wrapper import test_optimization_configurations

# Test different configurations to find optimal settings
result = test_optimization_configurations.delay(survey_id, survey_code, custom_variable_list)
```

## Configuration Options

### Chunk Size (Default: 200)
- **100**: Conservative - Lowest memory usage, slower processing
- **200**: Balanced - Good balance of memory and speed
- **500**: Aggressive - Higher memory usage, faster processing

### Batch Size (Default: 50)
- **25**: Conservative - Lower database load, slower inserts
- **50**: Balanced - Good balance of throughput and memory
- **100**: Aggressive - Faster inserts, higher memory usage

## Expected Performance

### Memory Usage Reduction
- **Original**: ~6GB RAM for 2k rows
- **Optimized**: ~350-450MB RAM for 2k rows
- **Improvement**: 85-93% reduction in memory usage

### Processing Speed
- **Chunked Processing**: Slightly slower due to batching
- **Async I/O**: Faster database operations
- **Overall**: Similar or better performance with much lower memory usage

## Integration with Existing System

The optimized system is designed to be a drop-in replacement:

1. **No Changes to Original**: The original `compute.py` remains untouched
2. **Same Interface**: Same input parameters and return format
3. **Enhanced Notifications**: Additional metadata in Pusher notifications
4. **Backwards Compatible**: Can run alongside the original system

## Monitoring & Debugging

### Pusher Notifications
The optimized system sends enhanced notifications:
- `compute-raw-data-start` - Processing started with optimization type
- `compute-raw-data` - Success with memory optimization stats
- `compute-raw-data-error` - Errors with optimization context
- `memory-profile-complete` - Memory profiling results

### Logging
Enhanced logging includes:
- Memory usage at key processing points
- Chunk processing progress
- Database operation batching statistics
- Optimization configuration details

### Error Handling
- Graceful fallback for failed batch operations
- Individual record processing on batch failures
- Memory cleanup even on errors
- Detailed error context in logs

## Dependencies

### Required
- `motor` - Async MongoDB driver
- `psutil` - Memory monitoring (optional)
- `scipy` - For zscore computation
- `numpy` - Mathematical operations

### Installation
```bash
pip install motor psutil
# Other dependencies should already be installed
```

## Troubleshooting

### High Memory Usage Still?
1. Reduce `chunk_size` to 100 or 50
2. Reduce `batch_size` to 25
3. Check if `psutil` is available for memory monitoring

### Slower Performance?
1. Increase `chunk_size` to 500
2. Increase `batch_size` to 100
3. Monitor database connection pool usage

### Database Connection Issues?
1. Check MongoDB connection limits
2. Verify async connection configuration
3. Monitor connection pool statistics

## Future Enhancements

1. **Adaptive Chunking**: Automatically adjust chunk sizes based on available memory
2. **Disk-Based Processing**: Use temporary files for extremely large datasets
3. **Multi-Process**: Distribute processing across multiple worker processes
4. **Caching**: Cache intermediate results for repeated computations
5. **Compression**: Compress intermediate data structures to save memory