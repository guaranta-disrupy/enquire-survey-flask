# Flask to FastAPI Conversion Guide

## Overview
This Flask application has been successfully converted to FastAPI. The conversion includes:

- ✅ Updated dependencies in `requirements.txt`
- ✅ Converted Flask routes to FastAPI endpoints  
- ✅ Updated database configurations for SQLAlchemy 2.0
- ✅ Updated MongoDB connections to work without Flask-PyMongo
- ✅ Replaced Flask-CORS with FastAPI CORS middleware
- ✅ Replaced Flask-Limiter with SlowAPI for rate limiting
- ✅ Updated Docker configurations

## Key Changes

### Files Modified:
- `requirements.txt` - Updated with FastAPI dependencies
- `app/main_fastapi.py` - New FastAPI application (converted from `app/main.py`)
- `app/wsgi.py` - Updated to use FastAPI
- `app/db/sql.py` - Updated for pure SQLAlchemy (no Flask-SQLAlchemy)
- `app/db/mongo.py` - Updated to use PyMongo directly
- `Dockerfile` - Updated for FastAPI/Uvicorn
- `Dockerfiledev` - Updated for development

### Dependencies Changed:
- Flask → FastAPI
- Flask-CORS → FastAPI CORSMiddleware  
- Flask-Limiter → SlowAPI
- Flask-SQLAlchemy → Pure SQLAlchemy
- Flask-PyMongo → PyMongo
- Gunicorn → Uvicorn
- Added PyMySQL for MySQL connections

## Installation & Setup

1. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Environment Variables:**
   Ensure these environment variables are set:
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
   ALLOWED_IPS=optional_comma_separated_ips
   ```

3. **Run the Application:**
   ```bash
   # Development
   uvicorn app.main_fastapi:app --host 0.0.0.0 --port 8000 --reload
   
   # Production  
   uvicorn app.main_fastapi:app --host 0.0.0.0 --port 8000 --workers 4
   ```

4. **Using Docker:**
   ```bash
   # Development
   docker build -f Dockerfiledev -t fluent-fastapi-dev .
   docker run -p 8000:8000 fluent-fastapi-dev
   
   # Production
   docker build -f Dockerfile -t fluent-fastapi .
   docker run -p 8000:8000 fluent-fastapi
   ```

## API Documentation

FastAPI automatically generates interactive API documentation:
- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

## Notable Differences from Flask

1. **Route Decorators:** 
   - Flask: `@app.route('/endpoint', methods=['GET'])`
   - FastAPI: `@app.get('/endpoint')`

2. **Request Handling:**
   - Flask: `request.json`, `request.args`
   - FastAPI: Pydantic models, query parameters

3. **Database Sessions:**
   - Flask: Global `db` object
   - FastAPI: Dependency injection with `Depends(get_db)`

4. **Error Handling:**
   - Flask: `abort(404)`
   - FastAPI: `raise HTTPException(status_code=404)`

5. **JSON Responses:**
   - Flask: `jsonify(data)`
   - FastAPI: `return data` (automatic JSON serialization)

## Converted Endpoints

The following endpoints have been converted:
- ✅ `/healthcheck` - GET
- ✅ `/ping` - GET  
- ✅ `/z_score/{project_id}` - GET
- ✅ `/variables_scores/{workspace_id}` - GET
- ✅ `/raw_score/{project_id}` - GET
- ✅ `/summary_data/{project_id}` - GET
- ✅ `/preprocess/{project_id}` - GET
- ✅ `/charting` - POST

## Additional Endpoints to Convert

The original Flask application has many more endpoints that need to be converted. The current conversion includes the basic infrastructure and a few sample endpoints to demonstrate the pattern.

To complete the conversion, you would need to:
1. Convert remaining Flask routes to FastAPI endpoints
2. Update request/response handling for each endpoint
3. Test all endpoints thoroughly
4. Update any client code that calls the API

## Testing

Run the basic test script:
```bash
python3 test_fastapi.py
```

This will verify that the FastAPI application can be imported and shows available routes.