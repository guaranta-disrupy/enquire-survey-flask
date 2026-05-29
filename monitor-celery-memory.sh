#!/bin/bash

# Celery Memory Monitoring Script
# Usage: ./monitor-celery-memory.sh [container_name]

CONTAINER_NAME=${1:-celery_worker}
INTERVAL=${2:-5}

echo "🔍 Monitoring Celery worker memory usage for container: $CONTAINER_NAME"
echo "📊 Interval: ${INTERVAL} seconds"
echo "⏰ Started at: $(date)"
echo "================================================"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to format bytes to human readable
format_bytes() {
    local bytes=$1
    if [ $bytes -ge 1073741824 ]; then
        echo "$(echo "scale=2; $bytes/1073741824" | bc)GB"
    elif [ $bytes -ge 1048576 ]; then
        echo "$(echo "scale=2; $bytes/1048576" | bc)MB"
    elif [ $bytes -ge 1024 ]; then
        echo "$(echo "scale=2; $bytes/1024" | bc)KB"
    else
        echo "${bytes}B"
    fi
}

# Function to get memory color based on usage
get_memory_color() {
    local mem_mb=$1
    if [ $mem_mb -gt 800 ]; then
        echo $RED  # High usage
    elif [ $mem_mb -gt 500 ]; then
        echo $YELLOW  # Medium usage
    else
        echo $GREEN  # Low usage
    fi
}

# Check if container exists
if ! docker container inspect $CONTAINER_NAME > /dev/null 2>&1; then
    echo "❌ Container '$CONTAINER_NAME' not found!"
    echo "Available containers:"
    docker ps --format "table {{.Names}}\t{{.Status}}"
    exit 1
fi

# Monitor loop
iteration=0
while true; do
    iteration=$((iteration + 1))

    # Get container stats
    STATS=$(docker stats $CONTAINER_NAME --no-stream --format "{{.MemUsage}}\t{{.CPUPerc}}\t{{.MemPerc}}")

    if [ $? -eq 0 ]; then
        # Parse memory usage
        MEM_USAGE=$(echo $STATS | cut -d$'\t' -f1)
        CPU_PERC=$(echo $STATS | cut -d$'\t' -f2)
        MEM_PERC=$(echo $STATS | cut -d$'\t' -f3)

        # Extract current memory in MB
        CURRENT_MEM=$(echo $MEM_USAGE | cut -d'/' -f1 | sed 's/MiB//g' | sed 's/GiB//g' | tr -d ' ')

        # Convert GiB to MiB if needed
        if echo $MEM_USAGE | grep -q "GiB"; then
            CURRENT_MEM_MB=$(echo "scale=0; $CURRENT_MEM * 1024" | bc)
        else
            CURRENT_MEM_MB=$CURRENT_MEM
        fi

        # Get memory color
        MEM_COLOR=$(get_memory_color $CURRENT_MEM_MB)

        # Check if worker is processing tasks
        ACTIVE_TASKS=$(docker exec $CONTAINER_NAME celery -A celery_app inspect active 2>/dev/null | grep -c "tasks" || echo "0")

        # Status indicator
        if [ $ACTIVE_TASKS -gt 0 ]; then
            STATUS="${BLUE}[ACTIVE]${NC}"
        else
            STATUS="${GREEN}[IDLE]${NC}"
        fi

        # Print status
        printf "[%s] %s Memory: ${MEM_COLOR}%s${NC} | CPU: %s | Active Tasks: %s | Iteration: %d\n" \
            "$(date '+%H:%M:%S')" \
            "$STATUS" \
            "$MEM_USAGE" \
            "$CPU_PERC" \
            "$ACTIVE_TASKS" \
            "$iteration"

        # Warning thresholds
        if [ ${CURRENT_MEM_MB%.*} -gt 800 ]; then
            echo "⚠️  ${RED}HIGH MEMORY USAGE WARNING!${NC} Consider restarting worker or optimizing configuration"
        fi

    else
        echo "❌ Failed to get stats for container $CONTAINER_NAME"
    fi

    sleep $INTERVAL
done