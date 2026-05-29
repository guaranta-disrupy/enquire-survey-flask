# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a **Flask-to-FastAPI converted application** for data analysis and visualization, particularly focused on statistical analysis, clustering, and survey data processing. The application handles both SQL (MySQL) and NoSQL (MongoDB) databases and provides APIs for data processing, statistical computations, and generating visualizations.

## Architecture

### Core Application Structure
- **`app/main_fastapi.py`** - Main FastAPI application with converted endpoints
- **`app/main.py`** - Original Flask application (legacy, archived in `app/archive/`)
- **`app/db/sql.py`** - SQLAlchemy models and database connection for MySQL
- **`app/db/mongo.py`** - MongoDB connection and document models
- **`app/helpers.py`** - Data processing utilities and database query helpers
- **`app/clustering.py`** - Machine learning clustering algorithms and analysis
- **`app/functions/func.py`** - Utility functions including authentication helpers

### Chart Generation Architecture
The chart generation system has been modularized into separate files for better organization:
- **`app/charts/excel_xlsxwriter.py`** - Excel chart generation using xlsxwriter library
- **`app/charts/pdf_generator.py`** - PDF chart generation using matplotlib and reportlab
- **`app/charts/pptx_generator.py`** - PowerPoint chart generation using python-pptx library

**Chart Generation Features:**
- **Excel Output**: Native Excel charts with professional styling, dynamic sizing, borderless pie charts, and smart axis scaling
- **PDF Output**: High-quality charts with matplotlib, Segoe UI fonts, professional layout with ReportLab, and enhanced data tables
- **PowerPoint Output**: Professional PowerPoint presentations with native charts, dynamic scaling, text wrapping, and intelligent data tables
- **Unified Scaling**: Consistent dynamic axis scaling across all formats (0% start, 20% padding, 100% cap)
- **Smart Totals**: Automatic total row generation with intelligent multiple-select question detection
- **Professional Typography**: Segoe UI font family throughout all formats for consistency
- **Shared Utilities**: Color scheme management for consistent styling across formats (default, blue, green, warm, cool, monochrome)
- **Modular Design**: Each output format is self-contained for easy maintenance

**PowerPoint Generation Features:**
- **Professional Presentation Layout**: Title slide with workspace name and individual chart slides
- **Native PowerPoint Charts**: Pie charts and column charts with proper data integration
- **Dynamic Axis Scaling**: Smart scaling from 0% with 20% padding, capped at 100% maximum for percentage data
- **Multi-Color Support**: Each bar/pie slice uses different colors from selected color scheme
- **Data Labels**: Whole number percentages displayed on charts (40%, 25%, etc.)
- **Integrated Data Tables**: Compact, dynamically-sized tables with total rows
- **Text Wrapping**: Long chart titles automatically wrap to prevent overlaps
- **Professional Typography**: Segoe UI font throughout with consistent styling
- **Smart Increments**: Y-axis displays in 10% increments (0, 10, 20, 30, etc.)
- **Responsive Design**: Charts and tables adjust size based on data content
- **Intelligent Totals**: Count and percentage totals with special handling for multiple-select questions
- **Multiple Select Detection**: Automatically detects multi-select questions and shows "-" for percentage totals

**Excel Generation Enhancements:**
- **Dynamic Chart Height**: Charts automatically resize based on title length and data rows
- **Borderless Pie Charts**: Clean, flat 2D pie charts without borders or 3D effects
- **Proper Number Formatting**: Count columns show whole numbers, percentages show decimals
- **Dynamic Axis Scaling**: Same smart scaling as PowerPoint (0% start, 20% padding, 100% cap)
- **Clean Layout**: Removed "Responses" axis labels for cleaner appearance
- **Professional Spacing**: Optimized chart positioning and spacing throughout workbook

**PDF Generation Improvements:**
- **Cross-Platform Fonts**: Segoe UI with graceful fallback to Helvetica
- **Enhanced Table Styling**: Professional total rows with distinct formatting
- **Dynamic Axis Scaling**: Consistent scaling strategy across all formats
- **Whole Number Formatting**: Proper count formatting in data tables

### Database Architecture
The application uses a **hybrid database approach**:
- **MySQL/MariaDB** (via SQLAlchemy) - Stores structured data, user information, projects, and metadata
- **MongoDB** (via PyMongo) - Stores analysis records, z-scores, raw scores, and demographic data

Key database models:
- SQL: `AnalysisProject`, `AnalysisFolder`, `User`, `Team`, `ClusterSummary`, etc.
- MongoDB: `AnalysisRecord`, `ZScoreRecord`, `RawScoreRecord`, `DemographicRecord`

### Authentication & Security
- **Authentication**: Sanctum token verification via external Laravel API
- **Rate Limiting**: SlowAPI for endpoint rate limiting (500/minute default)
- **IP Filtering**: Optional IP whitelist via `ALLOWED_IPS` environment variable
- **CORS**: Configured for cross-origin requests

## Development Commands

### Docker Development
```bash
# Build development image (only when needed)
make build_dev

# Build production image
make build

# Run with Docker Compose
docker compose up -d fluent-fastapi

# View logs for debugging (most common for development)
docker logs fluent-fastapi
docker logs fluent-fastapi --tail 50  # Last 50 lines
docker logs fluent-fastapi -f         # Follow logs in real-time

# Restart container after code changes
docker restart fluent-fastapi

# Enter container shell
docker exec -it fluent-fastapi bash
```

### Git Operations
- `git status` - Check repository status (can run directly on host)
- `git add .` - Stage all changes
- `git commit -m "message"` - Commit changes
- `git push` - Push to remote repository
- `git pull` - Pull latest changes from remote
- `git branch` - List branches
- `git checkout -b branch-name` - Create and switch to new branch
- `git log --oneline` - View commit history
- **GitHub Upload**: When user says "github upload", execute: `git add .`, `git commit`, `git pull origin [current-branch]`, `git push origin [current-branch]` always specifying the current branch for pull and push operations.

### Database Management
```bash
# Clear Python cache (if import issues occur)
find . -name "*.pyc" -delete
find . -name "__pycache__" -exec rm -rf {} +
```

## Key Environment Variables

Required for database connections:
```bash
MYSQL_USER=your_mysql_user
MYSQL_PASSWORD=your_mysql_password
MYSQL_HOST=your_mysql_host
MYSQL_PORT=your_mysql_port
MYSQL_DATABASE=your_mysql_database

MONGODB_USERNAME=your_mongodb_user
MONGODB_PASSWORD=your_mongodb_password
MONGODB_URI=your_mongodb_uri
MONGODB_DATABASE=your_mongodb_database

APP_HOST_API=your_laravel_api_url  # For Sanctum authentication
ALLOWED_IPS=optional_comma_separated_ips
```

## Flask to FastAPI Conversion Status

### Conversion Principles Applied
1. **Database Sessions**: Functions that need database access now accept optional `db_session` parameter instead of using Flask's global `db` object
2. **Request Handling**: Converted from Flask's `request.json` to FastAPI's Pydantic models and dependency injection
3. **Authentication**: Converted Flask decorators to FastAPI dependencies using `Depends()`
4. **Error Handling**: Changed from Flask's `abort()` to FastAPI's `HTTPException`
5. **Response Handling**: Removed Flask's `jsonify()` - FastAPI handles JSON automatically

### Converted Endpoints
- ✅ `/healthcheck` - Basic health check
- ✅ `/ping` - Database connection test
- ✅ `/z_score/{project_id}` - Z-score computation
- ✅ `/variables_scores/{workspace_id}` - Variable scoring
- ✅ `/raw_score/{project_id}` - Raw score processing
- ✅ `/summary_data/{project_id}` - Data summarization
- ✅ `/preprocess/{project_id}` - Data preprocessing
- ✅ `/generate_excel_charts_xlsxwriter` - Chart generation (Excel)
- ✅ `/generate_pdf_charts` - Chart generation (PDF)
- ✅ `/generate_powerpoint_charts` - Chart generation (PowerPoint)

### Helper Function Patterns
When adding new functions that need database access:
```python
def your_function(param1, param2, db_session=None):
    if db_session is None:
        db_session = SessionLocal()
        should_close = True
    else:
        should_close = False
    
    try:
        # Your database operations here
        result = db_session.query(...).all()
        return result
    finally:
        if should_close:
            db_session.close()
```

## Data Processing Pipeline

The application follows this typical data flow:
1. **Data Ingestion** - Raw survey/analysis data stored in MongoDB
2. **Data Processing** - Statistical computations (z-scores, preprocessing) 
3. **Analysis** - Machine learning clustering, regression analysis
4. **Visualization** - Chart generation (radar charts, silhouette plots)
5. **Export** - Excel workbook generation with analysis results

## API Documentation

FastAPI automatically generates interactive documentation:
- **Swagger UI**: http://localhost:5001/docs (development) / http://localhost:8000/docs (production)
- **ReDoc**: http://localhost:5001/redoc (development) / http://localhost:8000/redoc (production)

## Common Issues & Solutions

### Import Errors After Flask Conversion
- Clear Python cache: `find . -name "*.pyc" -delete && find . -name "__pycache__" -exec rm -rf {} +`
- Restart container: `docker restart fluent-fastapi`
- Check for remaining Flask imports in modules

### Database Session Issues
- Always pass `db_session` parameter when calling helper functions from FastAPI endpoints
- Use `Depends(get_db)` in FastAPI route parameters for automatic session management

### MongoDB Connection Issues
- Verify `MONGODB_URI` format and credentials

## Port Configuration
- **Development**: Port 5001 (local development)
- **Production**: Port 8000 (Dockerfile default)
- **Container Internal**: Port 8000
- **Docker Compose**: Exposes on port 5001 via Traefik
- **Healthcheck**: Uses port 8000

The application logs to `logs/fastapi_YYYY-MM-DD.log` files automatically.

## Dependency Management

**IMPORTANT**: Do not install dependencies manually. All required libraries are managed by the user and listed in `requirements.txt`. If you need a new library, inform the user and they will install it for you.

**Key Chart Generation Dependencies:**
- `xlsxwriter>=3.0.0` - Excel chart generation with native charts
- `matplotlib>=3.5.0` - PDF chart generation with high-quality plots  
- `reportlab>=3.6.0` - PDF document layout and styling
- `python-pptx>=1.0.2` - PowerPoint presentation generation with native charts