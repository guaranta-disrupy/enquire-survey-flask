from fastapi import FastAPI, HTTPException, Request, Depends, Response, File, UploadFile, Form
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy.sql import text
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.sql import func
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from fastapi.responses import StreamingResponse
import os
import csv
import tempfile
import shutil
import io
import zipfile
import math
import matplotlib.pyplot as plt
import matplotlib.patheffects as PathEffects
import numpy as np
import cv2
from matplotlib.colors import to_rgb
from sklearn.metrics import silhouette_score, silhouette_samples
from sklearn.cluster import KMeans
from scipy.stats import zscore
from collections import Counter, defaultdict
import seaborn as sns
import base64
from PIL import Image, ImageEnhance
from rembg import remove
from app.db.sql import get_db, get_act_db, SessionLocal, SessionLocalAct, engine, Base, Crosstab, Record, ActRecord, Workspace, Widget, Survey, ClusterWorkspace, User, Team, ClusterSummary, AnalysisProject, AnalysisFolder, AnalysisCluster, PathAnalysis, SurveyWorkspace, ActProject, ActVariable, Filter, Group
from app.db.mongo import AnalysisRecord, ZScoreRecord, RawScoreRecord, DemographicRecord, PathScore, AdvancedRawDataRecord, BrandScoreRecord #, BrandScore
from app.charts.excel_xlsxwriter import create_excel_with_charts_xlsxwriter
from app.charts.pdf_generator import create_pdf_with_charts
from app.charts.pptx_generator import create_powerpoint_with_charts
import pandas as pd  # type: ignore
from logging.config import dictConfig
import re
import json
import requests # type: ignore
from functools import wraps
import base64
import hmac
import hashlib
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font
from io import BytesIO, StringIO
import pyreadstat  # type: ignore
import pandas as pd
from app.functions.func import evaluate_formula, convert_datetime, verify_sanctum_token
from app.helpers import normalize_text, get_matched_name_pair, _get_matched_values, build_value_records, _get_matched_scores, get_filtered_items, build_score_matrix, build_value_matrix, build_score_records, _get_all_scores, all_scores, clean_var_name, run_multiple_regression, pivot_scores, compute_mean_scores, group_regression_by_group_name, run_silhouette_analysis, get_demographic_data, calculate_per_cluster_demographics, debug_database_structure, extract_group_selected_labels, build_group_paired_labels, fetch_participant_ids_per_group
from itertools import zip_longest
import unicodedata
from app.clustering import get_cluster_data, create_respondent_workbook, compute_demographics_by_cluster, create_cluster_workbook, save_analysis_to_db, parse_analysis_data, run_kmeans_clustering, load_clustering_data, validate_clustering_vectors
from app.celery_app import celery_app
from app.tasks.spss_export import convert_csv_to_spss
from app.tasks.compute import compute_raw_data
from app.tasks.compute_celery_wrapper import (
    compute_raw_data_optimized,
    compute_raw_data_optimized_chunked,
    profile_memory_usage,
    test_optimization_configurations
)
from app.helpers import get_matched_data, get_matched_data_pair, get_matched_ranking_data, compute_pairwise_data, compute_demotable_data, compute_pairwise_data_v2, compute_average_data, compute_ranking_data, compute_anova_summary, build_brand_mapping, get_brc_lookup, get_filtered_participant_ids
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler

# -------------------------------------------------------------------
# NATURAL 2× IMAGE ENHANCEMENT CONFIG (Soft Denoise + Soft Sharpen)
# -------------------------------------------------------------------
SCALE_FACTOR = 2.0          # Fixed at 2× resolution
DENOISE_STRENGTH = 3        # Low, natural denoising (2–4 ideal)
USM_AMOUNT = 0.2            # Very gentle sharpening
USM_RADIUS_SIGMA = 1.0      # Soft Gaussian radius
BLEND_SHARP = 0.30          # 30% sharpen, 70% original (natural look)
BLEND_ORIGIN = 0.70

import logging
logger = logging.getLogger(__name__)


# Configure logging
today = datetime.today().strftime('%Y-%m-%d')
os.makedirs('logs', exist_ok=True)
dictConfig(
    {
        "version": 1,
        "formatters": {
            "default": {
                "format": "[%(asctime)s] %(levelname)s | %(module)s >>> %(message)s",
                "datefmt": "%B %d, %Y %H:%M:%S %Z",
            }
        },
        "handlers": {
            "file": {
                "class": "logging.FileHandler",
                "filename": f"logs/fastapi_{today}.log",
                "formatter": "default",
            },
            "console": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": "default",
            },
        },
        "root": {"level": "DEBUG", "handlers": ["file", "console"]},
    }
)

# Create FastAPI app
app = FastAPI(title="Fluent Flask API", description="Converted from Flask to FastAPI", version="1.0.0")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://fluent.test", "https://fluent.test", "https://app.connoisseur-suite.co.uk", "https://app.connoisseur-suite.com", "https://assets.connoisseur-suite.com", "https://assets.connoisseur-suite.co.uk", "http://image-editor.test", "https://image-editor.test"],  # Allow both HTTP and HTTPS
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

# Rate limiting
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

@app.on_event("startup")
async def startup_event():
    """Initialize application on startup"""
    try:
        # Create unique index for AdvancedRawDataRecord to prevent duplicates
        AdvancedRawDataRecord.create_unique_index()
        print("✅ Application startup complete - AdvancedRawDataRecord unique index initialized")
    except Exception as e:
        print(f"⚠️  Startup warning: {e}")
        # Continue startup even if index creation fails

# Get the ALLOWED_IPS from environment variables
allowed_ips_str = os.getenv('ALLOWED_IPS', '')
if allowed_ips_str:
    ALLOWED_IPS = set(allowed_ips_str.split(','))
else:
    ALLOWED_IPS = set()

# PUSHER_APP_KEY = os.getenv("PUSHER_APP_KEY")
# PUSHER_APP_SECRET = os.getenv("PUSHER_APP_SECRET")

def check_ip(request: Request):
    """Check if the client IP is allowed"""
    if not ALLOWED_IPS:
        return
    
    client_ip = request.client.host
    if client_ip not in ALLOWED_IPS:
        raise HTTPException(status_code=403, detail="Forbidden")

def verify_sanctum_auth(request: Request):
    """FastAPI dependency to verify Sanctum token"""
    token = request.headers.get('Authorization')
    if not verify_sanctum_token(token):
        raise HTTPException(status_code=401, detail="Unauthorized")

def convert_numpy_to_json(obj):
    """Convert numpy arrays and other non-JSON serializable objects to JSON serializable types"""
    if hasattr(obj, 'tolist'):  # numpy arrays, numpy scalars
        return obj.tolist()
    elif isinstance(obj, dict):
        return {key: convert_numpy_to_json(value) for key, value in obj.items()}
    elif isinstance(obj, list):
        return [convert_numpy_to_json(item) for item in obj]
    elif isinstance(obj, tuple):
        return [convert_numpy_to_json(item) for item in obj]
    else:
        return obj

def safe_convert_to_numeric(value, default=0.0):
    """Safely convert a value to numeric type with proper error handling"""
    if value is None:
        return default
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    elif isinstance(value, bool):
        return 1.0 if value else 0.0
    elif isinstance(value, str):
        try:
            # Try to convert string to float
            return float(value)
        except (ValueError, TypeError):
            # If conversion fails, return default
            return default
    else:
        # For any other type, try to convert to float
        try:
            return float(value)
        except (ValueError, TypeError):
            return default

def sanitize_spss_name(name):
    """Sanitize variable names for SPSS compatibility"""
    # Convert to string first
    name = str(name)
    # Replace illegal characters with underscores
    # SPSS variable names can only contain letters, numbers, underscores, $, @, #
    # First character must be a letter
    import re
    # Replace all illegal characters with underscores
    name = re.sub(r'[^a-zA-Z0-9_$@#]', '_', name)
    # Ensure first character is a letter (if it's not, prepend 'var_')
    if name and not name[0].isalpha():
        name = 'var_' + name
    # Truncate to 64 characters
    name = name[:64]
    # Ensure it's not empty
    if not name:
        name = 'unnamed_var'
    return name

def sanitize_spss_label(label):
    """Sanitize value labels for SPSS compatibility"""
    # Convert to string and truncate to 120 characters
    label = str(label)[:120]
    # Replace problematic characters that might cause issues
    # Keep most characters but replace some that commonly cause problems
    import re
    # Replace null bytes and other control characters
    label = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', label)
    return label

# Middleware to check IP
@app.middleware("http")
async def ip_filter_middleware(request: Request, call_next):
    if ALLOWED_IPS:
        client_ip = request.client.host
        if client_ip not in ALLOWED_IPS:
            return JSONResponse(status_code=403, content={"detail": "Forbidden"})
    
    response = await call_next(request)
    return response

# Pydantic models for Excel chart generation
from typing import Union

class ExcelChartsRequest(BaseModel):
    workspace_id: int

# Create tables
Base.metadata.create_all(bind=engine)

@app.on_event("startup")
async def startup_event():
    """Initialize application on startup"""
    try:
        # Create unique index for AdvancedRawDataRecord to prevent duplicates
        AdvancedRawDataRecord.create_unique_index()
        print("✅ Application startup complete - AdvancedRawDataRecord unique index initialized")
    except Exception as e:
        print(f"⚠️  Startup warning: {e}")
        # Continue startup even if index creation fails

@app.get("/generate_raw_data")
async def generate_raw_data(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        survey_id = request.query_params.get("survey_id")
        survey_code = request.query_params.get("survey_code")
        custom_variable = request.query_params.get("custom_variable")
        if custom_variable is None:
            return {"status": "custom_variable required"}
        # Support both single and comma-separated multiple survey_ids
        if isinstance(custom_variable, str):
            custom_variable_list = [sid for sid in custom_variable.split(",") if sid.strip()]
        else:
            custom_variable_list = [custom_variable]
        # Use optimized version by default for better memory usage
        task = compute_raw_data_optimized.delay(survey_id, survey_code, custom_variable_list)
        return {"task_id": task.id, "status": "queued", "optimization": "memory-optimized"}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/generate_raw_data_original")
async def generate_raw_data_original(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Original compute raw data endpoint (fallback)
    Use this if you need the original non-optimized version for comparison or troubleshooting
    """
    try:
        survey_id = request.query_params.get("survey_id")
        survey_code = request.query_params.get("survey_code")
        custom_variable = request.query_params.get("custom_variable")
        if custom_variable is None:
            return {"status": "custom_variable required"}
        # Support both single and comma-separated multiple survey_ids
        if isinstance(custom_variable, str):
            custom_variable_list = [sid for sid in custom_variable.split(",") if sid.strip()]
        else:
            custom_variable_list = [custom_variable]
        # Use original version
        task = compute_raw_data.delay(survey_id, survey_code, custom_variable_list)
        return {"task_id": task.id, "status": "queued", "optimization": "original"}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/generate_raw_data_chunked")
async def generate_raw_data_chunked(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Memory-optimized compute with configurable chunk and batch sizes

    Query parameters:
    - survey_id: Survey identifier
    - survey_code: Survey code
    - custom_variable: Comma-separated list of variables
    - chunk_size: Records per processing chunk (default: 50, range: 50-1000)
    - batch_size: Records per database batch (default: 10, range: 10-200)
    - zscore_batch_size: Variables per z-score batch (default: 50, range: 5-100)
    - compute_zscores: true/false to enable z-score computation (default: true)
    - include_metadata: true/false to include metadata fields (default: true)
    """
    try:
        survey_id = request.query_params.get("survey_id")
        survey_code = request.query_params.get("survey_code")
        custom_variable = request.query_params.get("custom_variable")
        chunk_size = int(request.query_params.get("chunk_size", 50))
        batch_size = int(request.query_params.get("batch_size", 10))
        zscore_batch_size = int(request.query_params.get("zscore_batch_size", 50))
        compute_zscores = request.query_params.get("compute_zscores", "true").lower() == "true"
        include_metadata = request.query_params.get("include_metadata", "true").lower() == "true"

        if custom_variable is None:
            return {"status": "custom_variable required"}

        # Validate chunk_size and batch_size ranges
        chunk_size = max(50, min(1000, chunk_size))  # Clamp to 50-1000
        batch_size = max(10, min(200, batch_size))   # Clamp to 10-200
        zscore_batch_size = max(5, min(100, zscore_batch_size))  # Clamp to 5-100

        # Support both single and comma-separated multiple survey_ids
        if isinstance(custom_variable, str):
            custom_variable_list = [sid for sid in custom_variable.split(",") if sid.strip()]
        else:
            custom_variable_list = [custom_variable]

        task = compute_raw_data_optimized_chunked.delay(
            survey_id,
            survey_code,
            custom_variable_list,
            chunk_size,
            batch_size,
            zscore_batch_size,
            compute_zscores,
            include_metadata,
        )
        return {
            "task_id": task.id,
            "status": "queued",
            "optimization": "chunked-memory-optimized",
            "chunk_size": chunk_size,
            "batch_size": batch_size,
            "zscore_batch_size": zscore_batch_size,
            "compute_zscores": compute_zscores,
            "include_metadata": include_metadata,
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/profile_compute_memory")
async def profile_compute_memory(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Profile memory usage of compute operations
    Compares original vs optimized versions for performance analysis
    """
    try:
        survey_id = request.query_params.get("survey_id")
        survey_code = request.query_params.get("survey_code")
        custom_variable = request.query_params.get("custom_variable")

        if custom_variable is None:
            return {"status": "custom_variable required"}

        # Support both single and comma-separated multiple survey_ids
        if isinstance(custom_variable, str):
            custom_variable_list = [sid for sid in custom_variable.split(",") if sid.strip()]
        else:
            custom_variable_list = [custom_variable]

        task = profile_memory_usage.delay(survey_id, survey_code, custom_variable_list)
        return {
            "task_id": task.id,
            "status": "queued",
            "type": "memory-profiling"
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/test_compute_configurations")
async def test_compute_configurations(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Test different optimization configurations to find optimal settings
    Tests conservative, balanced, and aggressive configurations
    """
    try:
        survey_id = request.query_params.get("survey_id")
        survey_code = request.query_params.get("survey_code")
        custom_variable = request.query_params.get("custom_variable")

        if custom_variable is None:
            return {"status": "custom_variable required"}

        # Support both single and comma-separated multiple survey_ids
        if isinstance(custom_variable, str):
            custom_variable_list = [sid for sid in custom_variable.split(",") if sid.strip()]
        else:
            custom_variable_list = [custom_variable]

        task = test_optimization_configurations.delay(survey_id, survey_code, custom_variable_list)
        return {
            "task_id": task.id,
            "status": "queued",
            "type": "configuration-testing"
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/generate_custom_variable")
async def generate_custom_variable(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        survey_id = request.query_params.get("survey_id")
        variable_names = request.query_params.get("variable_names")
        if variable_names is None:
            return {"status": "variable_names required"}
        if survey_id is None:
            return {"status": "survey_id required"}
        
        # Support both single and comma-separated multiple variable_names
        if isinstance(variable_names, str):
            variable_names_list = [var.strip() for var in variable_names.split(",") if var.strip()]
        else:
            variable_names_list = [variable_names]
        
        # Convert survey_id to int if it's a string
        try:
            survey_id = int(survey_id)
        except (ValueError, TypeError):
            return {"status": "invalid survey_id"}
        
        # Query AdvancedRawDataRecord by survey_id
        # The structure has raw_scores and z_scores as dictionaries where keys are variable names
        # Find records where raw_scores contains any of the requested variable names as keys
        query = {
            "survey_id": survey_id,
            "raw_scores": {"$exists": True}
        }
        
        # Add condition to check if any of the variable names exist as keys in raw_scores
        if variable_names_list:
            # Use $or to check if any of the variable names exist as keys in raw_scores
            variable_conditions = []
            for var_name in variable_names_list:
                variable_conditions.append({f"raw_scores.{var_name}": {"$exists": True}})
            
            if variable_conditions:
                query["$or"] = variable_conditions
        
        try:
            print(f"DEBUG: Executing query: {query}")
            records_cursor = AdvancedRawDataRecord.find(query)
            print("DEBUG: Query executed successfully")
            
            # Convert cursor to list of dictionaries for JSON serialization
            records_list = []
            found_variables_map = {}
            
            # Initialize found_variables structure for all requested variables
            for var_name in variable_names_list:
                found_variables_map[var_name] = {
                    "variable": var_name,
                    # Collect aligned pairs to keep indices matched across collections
                    "_pairs": [],
                    "_seen": set(),
                }
            
            for record in records_cursor:
                # Convert ObjectId to string for JSON serialization
                if '_id' in record:
                    record['_id'] = str(record['_id'])
                
                records_list.append(record)
                
                # Check which variables were found and collect their values from ALL records
                if 'raw_scores' in record and isinstance(record['raw_scores'], dict):
                    for var_name in variable_names_list:
                        if var_name in record['raw_scores']:
                            raw_value = record['raw_scores'][var_name]
                            
                            # Compute aligned score/value with deduped pairs
                            score_val = None
                            rt_val = None
                            if isinstance(raw_value, list) and len(raw_value) >= 2:
                                # Raw data structure: [score, brc, minmax_rt, rt, label]
                                if len(raw_value) > 0 and raw_value[0] is not None:
                                    score_val = raw_value[0]
                                if len(raw_value) > 3 and raw_value[3] is not None:
                                    rt_val = raw_value[3]
                            elif isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
                                score_val = float(raw_value)
                                rt_val = str(raw_value)
                            elif isinstance(raw_value, str):
                                # Use safe conversion for consistent data types
                                score_val = safe_convert_to_numeric(raw_value, 0.0)
                                rt_val = raw_value
                            elif isinstance(raw_value, bool):
                                score_val = 1.0 if raw_value else 0.0
                                rt_val = str(raw_value)
                            else:
                                score_val = 0.0
                                rt_val = str(raw_value) if raw_value is not None else ""
                            
                            # Only add pair if at least one is not None/empty
                            if score_val is not None or (isinstance(rt_val, str) and rt_val != ""):
                                pair = (score_val, rt_val)
                                bucket = found_variables_map[var_name]
                                if pair not in bucket["_seen"]:
                                    bucket["_pairs"].append(pair)
                                    bucket["_seen"].add(pair)
            
            # Build array (no var_name keys) and split pairs into aligned collections
            found_variables = []
            for var_name in variable_names_list:
                item = found_variables_map.get(var_name)
                if not item:
                    continue
                pairs = item["_pairs"]
                score_collection = [p[0] for p in pairs]
                value_collection = [p[1] for p in pairs]
                found_variables.append({
                    "key": item["variable"],
                    "variable": item["variable"],
                    "selection_mode": None,
                    "part": 0,
                    "score_collection": score_collection,
                    "value_collection": value_collection,
                })
            
            print(f"DEBUG: Processed {len(records_list)} records")
            print(f"DEBUG: Found variables: {found_variables}")
            
            return {
                "status": "success", 
                "survey_id": survey_id, 
                "custom_vars": found_variables,
            }
            
        except Exception as query_error:
            print(f"DEBUG: Error in query execution: {query_error}")
            import traceback
            print(f"DEBUG: Traceback: {traceback.format_exc()}")
            raise query_error
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/generate_breakouts_ids")
async def generate_breakouts_ids(
    request: Request,
    db: Session = Depends(get_db)
):     
    try:
        survey_ids = request.query_params.get("survey_ids")
        if survey_ids is None:
            return {"status": "survey_ids required"}
        # Support both single and comma-separated multiple survey_ids
        if isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid.strip()]
        else:
            survey_ids_list = [int(survey_ids)]
        breakouts_raw = request.query_params.get("breakouts")
        if breakouts_raw:
            try:
                breakouts = json.loads(breakouts_raw)
            except Exception:
                breakouts = []
        else:
            breakouts = []
        
        breakout_ids = []
        filter_ids = []
        group_paired_labels = []  # Array of objects like [{"Age": "Male"}, {"Age": "Female"}]
        
        for breakout in breakouts:
            breakout_type = breakout.get("type")
            breakout_id = breakout.get("id")
            breakout_selected_index = breakout.get("selected_index")
            
            if breakout_type == "breakout":
                # Special case: breakout_id = 0 means "All Sample"
                if breakout_id == 0:
                    # Get all participant IDs from the survey(s)
                    try:
                        all_participants_query = {"survey_id": {"$in": survey_ids_list}}
                        all_records = AdvancedRawDataRecord.find(all_participants_query, {"participant_id": 1})
                        all_participant_ids = [str(record.get("participant_id")) for record in all_records if record.get("participant_id")]
                        
                        # Add "All Sample" to group_paired_labels
                        group_paired_labels.append({"All Sample": [0, "All Sample"]})
                        
                    except Exception as e:
                        import traceback
                        traceback.print_exc()
                        all_participant_ids = []
                else:
                    # Query Group table based on id
                    group = db.query(Group).filter(Group.id == breakout_id).first()
                    if group:
                        # Get labels from group.config.criteria based on selected_index
                        labels = extract_group_selected_labels(group.config, breakout_selected_index)
                        
                        # Store group with extracted labels
                        group_data = {
                            'id': group.id,
                            'name': group.name,
                            'config': group.config,
                            'selected_labels': labels,
                            'selected_index': breakout_selected_index
                        }
                        breakout_ids.append(group_data)

                        # Build paired labels entries
                        group_paired_labels.extend(
                            build_group_paired_labels(group.name, group.id, labels)
                        )
            elif breakout_type == "filter":
                # Query Filter table based on id
                filter_obj = db.query(Filter).filter(Filter.id == breakout_id).first()
                if filter_obj:
                    # Store filter with participant IDs (comma-separated string)
                    ids_str = str((filter_obj.details or {}).get("ids") or "")
                    ids_list = [pid.strip() for pid in ids_str.split(',') if pid and pid.strip()]
                    filter_data = {
                        'id': filter_obj.id,
                        'name': filter_obj.name,
                        'participant_ids': ",".join(ids_list),
                        'sample_size': len(ids_list),
                    }
                    filter_ids.append(filter_data)
        
        # Get participant IDs from AdvancedRawDataRecord per group_paired_labels
        participant_ids_per_group = fetch_participant_ids_per_group(survey_ids_list, group_paired_labels)
        
        return {
            "filter_participant_ids": filter_ids,
            "breakouts_participant_ids": participant_ids_per_group
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/get_statistical")
async def get_statistical(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        survey_ids = request.query_params.get("survey_ids")
        analysis_type = request.query_params.get("analysis_type")
        independent_variables_raw = request.query_params.get("independent_variables")
        confidence_level_raw = request.query_params.get("confidence_level")
        breakout_ids_raw = request.query_params.get("breakout_ids")
        filter_ids_raw = request.query_params.get("filter_ids")
        confidence_level = None
        if confidence_level_raw is not None:
            try:
                confidence_level = float(confidence_level_raw)
            except Exception:
                confidence_level = None
        if breakout_ids_raw:
            try:
                breakout_ids = json.loads(breakout_ids_raw)
            except Exception:
                breakout_ids = []
        else:
            breakout_ids = []
        if filter_ids_raw:
            try:
                filter_ids = json.loads(filter_ids_raw)
            except Exception:
                filter_ids = []
        else:
            filter_ids = []
        if independent_variables_raw:
            try:
                independent_variables = json.loads(independent_variables_raw)
            except Exception:
                independent_variables = []
        else:
            independent_variables = []
            
        dependent_variables_raw = request.query_params.get("dependent_variables")
        if dependent_variables_raw:
            try:
                dependent_variables = json.loads(dependent_variables_raw)
            except Exception:
                dependent_variables = []
        else:
            dependent_variables = []
        
        if survey_ids is None:
            return {"status": "survey_ids required"}
        # Support both single and comma-separated multiple survey_ids
        if isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid.strip()]
        else:
            survey_ids_list = [int(survey_ids)]
        # Use paired helper to fetch and align independent/dependent data
        pair = get_matched_data_pair(
            survey_ids_list,
            independent_variables,
            dependent_variables,
            use_zscore=False,
            fill_null=True,
            remove_null=False,
        )
        independent_records = pair.get("independent_records", [])
        dependent_records = pair.get("dependent_records", [])
        common_participant_ids = pair.get("common_participant_ids", [])

        if independent_records and dependent_records:
            # Convert _id to string for both lists
            for rec in independent_records:
                if isinstance(rec, dict) and "_id" in rec:
                    rec["_id"] = str(rec["_id"])
            for rec in dependent_records:
                if isinstance(rec, dict) and "_id" in rec:
                    rec["_id"] = str(rec["_id"])

            if str(analysis_type or '').lower() == 't_test':
                # If caller provided segment definitions (breakout_ids/filter_ids), compute per-segment ANOVA
                segments = []
                try:
                    for item in breakout_ids or []:
                        ids_str = item.get('participant_ids') or ''
                        seg_ids = [pid.strip() for pid in str(ids_str).split(',') if pid and pid.strip()]
                        segments.append({
                            'type': 'breakout',
                            'id': item.get('id'),
                            'name': item.get('name'),
                            'participant_ids': set(seg_ids),
                            'sample_size': int(item.get('sample_size') or 0),
                        })
                    for item in filter_ids or []:
                        ids_str = item.get('participant_ids') or ''
                        seg_ids = [pid.strip() for pid in str(ids_str).split(',') if pid and pid.strip()]
                        segments.append({
                            'type': 'filter',
                            'id': item.get('id'),
                            'name': item.get('name'),
                            'participant_ids': set(seg_ids),
                            'sample_size': int(item.get('sample_size') or 0),
                        })
                except Exception:
                    segments = []

                if segments:
                    segment_summaries = []
                    for seg in segments:
                        seg_ids = seg.get('participant_ids') or set()
                        indep_seg = [r for r in independent_records if str(r.get('participant_id')) in seg_ids]
                        dep_seg = [r for r in dependent_records if str(r.get('participant_id')) in seg_ids]
                        if not indep_seg or not dep_seg:
                            segment_summaries.append({
                                'type': seg.get('type'),
                                'id': seg.get('id'),
                                'name': seg.get('name'),
                                'sample_size': seg.get('sample_size'),
                                'summary': {
                                    'dependent_mapping': {},
                                    'respondents_base': {},
                                    'independents': []
                                }
                            })
                            continue
                        seg_summary = compute_anova_summary(
                            indep_seg,
                            dep_seg,
                            independent_variables,
                            dependent_variables,
                            confidence_level=confidence_level or 0.95,
                        )
                        segment_summaries.append({
                            'type': seg.get('type'),
                            'id': seg.get('id'),
                            'name': seg.get('name'),
                            'sample_size': seg.get('sample_size'),
                            'summary': seg_summary
                        })

                    return {
                        'status': 'success',
                        'analysis_type': 't_test',
                        'segments': segment_summaries
                    }

                # Fallback: compute overall ANOVA
                summary = compute_anova_summary(
                    independent_records,
                    dependent_records,
                    independent_variables,
                    dependent_variables,
                    confidence_level=confidence_level or 0.95,
                )
                return {
                    "status": "success",
                    "analysis_type": "t_test",
                    "summary": summary,
                }
            else:
                return {
                    "status": "success",
                    "independent_records": independent_records,
                    "dependent_records": dependent_records,
                    "common_participant_ids": common_participant_ids,
                }
        else:
            return {"status": "no_variables"}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/get_statistical_chisquare")
async def get_statistical_chisquare(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        try:
            body = await request.json()
        except Exception:
            body = {}

        survey_ids = body.get("survey_ids")
        analysis_type = body.get("analysis_type")
        independent_variables = body.get("independent_variables") or []
        dependent_variables = body.get("dependent_variables") or []
        breakout_ids = body.get("breakout_ids") or []
        filter_ids = body.get("filter_ids") or []
        use_min_max = body.get("use_min_max", False)

        if survey_ids is None:
            return {"status": "survey_ids required"}

        if isinstance(survey_ids, (list, tuple)):
            survey_ids_list = [int(sid) for sid in survey_ids]
        elif isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid.strip()]
        else:
            survey_ids_list = [int(survey_ids)]

        pair = get_matched_name_pair(
            survey_ids_list,
            independent_variables,
            dependent_variables,
            use_zscore=False,
            fill_null=True,
            remove_null=False,
            use_min_max=use_min_max
        )

        independent_records = pair.get("independent_records", [])
        dependent_records = pair.get("dependent_records", [])
        common_participant_ids = pair.get("common_participant_ids", [])

        if independent_records and dependent_records:
            for rec in independent_records:
                if isinstance(rec, dict) and "_id" in rec:
                    rec["_id"] = str(rec["_id"])
            for rec in dependent_records:
                if isinstance(rec, dict) and "_id" in rec:
                    rec["_id"] = str(rec["_id"])

            # Normalize analysis_type for chi-square detection; default this endpoint to chi-square
            analysis_type_str = str(analysis_type or '').strip().lower().replace(" ", "").replace("_", "").replace("-", "")

            if analysis_type_str in ("", "chisquare", "chisq", "chi2", "chisquared"):
                # Build contingency tables for ALL dependent vs ALL independent variable combinations
                dep_vars = [v.get("variable") for v in (dependent_variables or []) if v.get("variable")]
                indep_vars = [v.get("variable") for v in (independent_variables or []) if v.get("variable")]

                if not dep_vars or not indep_vars:
                    return {
                        "status": "no_variables",
                        "message": "At least one independent and one dependent variable are required for chi-square.",
                    }

                # Build quick lookups of participant_id -> data dict
                indep_by_pid = {rec.get("participant_id"): rec.get("data", {}) for rec in (independent_records or [])}
                dep_by_pid = {rec.get("participant_id"): rec.get("data", {}) for rec in (dependent_records or [])}

                chi_results = []
                for dep_var in dep_vars:
                    for indep_var in indep_vars:
                        # Counts with independent values as rows and dependent values as columns
                        table = {}
                        row_totals = {}
                        col_totals = {}
                        grand_total = 0

                        for pid in common_participant_ids:
                            indep_val = indep_by_pid.get(pid, {}).get(indep_var)
                            dep_val = dep_by_pid.get(pid, {}).get(dep_var)

                            if indep_val is None or dep_val is None:
                                continue

                            indep_key = str(indep_val)
                            dep_key = str(dep_val)

                            table.setdefault(indep_key, {})
                            table[indep_key].setdefault(dep_key, 0)
                            table[indep_key][dep_key] += 1

                            row_totals[indep_key] = row_totals.get(indep_key, 0) + 1
                            col_totals[dep_key] = col_totals.get(dep_key, 0) + 1
                            grand_total += 1

                        # Convert raw counts to objects including count and percentage of grand_total
                        table_with_percent_rows = {}
                        table_with_percent_cols = {}

                        # Row-wise (independent as rows, dependent as columns)
                        for indep_key, dep_counts in table.items():
                            table_with_percent_rows[indep_key] = {}
                            for dep_key, count in dep_counts.items():
                                percentage = (count / grand_total * 100.0) if grand_total else 0.0
                                table_with_percent_rows[indep_key][dep_key] = {
                                    "count": count,
                                    "percentage": percentage,
                                }

                        # Column-wise (dependent as rows, independent as columns)
                        for indep_key, dep_counts in table.items():
                            for dep_key, count in dep_counts.items():
                                table_with_percent_cols.setdefault(dep_key, {})
                                percentage = (count / grand_total * 100.0) if grand_total else 0.0
                                table_with_percent_cols[dep_key][indep_key] = {
                                    "count": count,
                                    "percentage": percentage,
                                }

                        chi_results.append({
                            "independent_variable": indep_var,
                            "dependent_variable": dep_var,
                            "contingency_table_rowwise": table_with_percent_rows,
                            "contingency_table_columnwise": table_with_percent_cols,
                            "row_totals": row_totals,
                            "col_totals": col_totals,
                            "total": grand_total,
                        })

                return {
                    "status": "success",
                    "analysis_type": "chi_square",
                    "results": chi_results,
                }

            else:
                return {
                    "status": "success",
                    "independent_records": independent_records,
                    "dependent_records": dependent_records,
                    "common_participant_ids": common_participant_ids,
                }
        else:
            return {"status": "no_variables"}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/get_statistical_post")
async def get_statistical_post(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        try:
            body = await request.json()
        except Exception:
            body = {}

        survey_ids = body.get("survey_ids")
        analysis_type = body.get("analysis_type")
        independent_variables = body.get("independent_variables") or []
        dependent_variables = body.get("dependent_variables") or []
        confidence_level_raw = body.get("confidence_level")
        breakout_ids = body.get("breakout_ids") or []
        filter_ids = body.get("filter_ids") or []
        use_min_max = body.get("use_min_max", False)

        confidence_level = None
        if confidence_level_raw is not None:
            try:
                confidence_level = float(confidence_level_raw)
            except Exception:
                confidence_level = None

        if survey_ids is None:
            return {"status": "survey_ids required"}

        if isinstance(survey_ids, (list, tuple)):
            survey_ids_list = [int(sid) for sid in survey_ids]
        elif isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid.strip()]
        else:
            survey_ids_list = [int(survey_ids)]

        pair = get_matched_data_pair(
            survey_ids_list,
            independent_variables,
            dependent_variables,
            use_zscore=False,
            fill_null=True,
            remove_null=False,
            use_min_max=use_min_max
        )

        independent_records = pair.get("independent_records", [])
        dependent_records = pair.get("dependent_records", [])
        common_participant_ids = pair.get("common_participant_ids", [])

        if independent_records and dependent_records:
            for rec in independent_records:
                if isinstance(rec, dict) and "_id" in rec:
                    rec["_id"] = str(rec["_id"])
            for rec in dependent_records:
                if isinstance(rec, dict) and "_id" in rec:
                    rec["_id"] = str(rec["_id"])

            if str(analysis_type or '').lower() == 't_test':
                segments = []
                try:
                    for item in breakout_ids or []:
                        ids_str = item.get('participant_ids') or ''
                        seg_ids = [pid.strip() for pid in str(ids_str).split(',') if pid and pid.strip()]
                        segments.append({
                            'type': 'breakout',
                            'id': item.get('id'),
                            'name': item.get('name'),
                            'participant_ids': set(seg_ids),
                            'sample_size': int(item.get('sample_size') or 0),
                        })
                    for item in filter_ids or []:
                        ids_str = item.get('participant_ids') or ''
                        seg_ids = [pid.strip() for pid in str(ids_str).split(',') if pid and pid.strip()]
                        segments.append({
                            'type': 'filter',
                            'id': item.get('id'),
                            'name': item.get('name'),
                            'participant_ids': set(seg_ids),
                            'sample_size': int(item.get('sample_size') or 0),
                        })
                except Exception:
                    segments = []

                if segments:
                    segment_summaries = []
                    for seg in segments:
                        seg_ids = seg.get('participant_ids') or set()
                        indep_seg = [r for r in independent_records if str(r.get('participant_id')) in seg_ids]
                        dep_seg = [r for r in dependent_records if str(r.get('participant_id')) in seg_ids]
                        if not indep_seg or not dep_seg:
                            segment_summaries.append({
                                'type': seg.get('type'),
                                'id': seg.get('id'),
                                'name': seg.get('name'),
                                'sample_size': seg.get('sample_size'),
                                'summary': {
                                    'dependent_mapping': {},
                                    'respondents_base': {},
                                    'independents': []
                                }
                            })
                            continue
                        seg_summary = compute_anova_summary(
                            indep_seg,
                            dep_seg,
                            independent_variables,
                            dependent_variables,
                            confidence_level=confidence_level or 0.95,
                            use_min_max=use_min_max,
                        )
                        segment_summaries.append({
                            'type': seg.get('type'),
                            'id': seg.get('id'),
                            'name': seg.get('name'),
                            'sample_size': seg.get('sample_size'),
                            'summary': seg_summary
                        })

                    return {
                        'status': 'success',
                        'analysis_type': 't_test',
                        'segments': segment_summaries
                    }

                summary = compute_anova_summary(
                    independent_records,
                    dependent_records,
                    independent_variables,
                    dependent_variables,
                    confidence_level=confidence_level or 0.95,
                    use_min_max=use_min_max,
                )
                return {
                    "status": "success",
                    "analysis_type": "t_test",
                    "summary": summary,
                }
            else:
                return {
                    "status": "success",
                    "independent_records": independent_records,
                    "dependent_records": dependent_records,
                    "common_participant_ids": common_participant_ids,
                }
        else:
            return {"status": "no_variables"}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/get_ranking")
async def get_ranking(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        # Expect JSON body from client
        try:
            body = await request.json()
        except Exception:
            body = {}

        survey_ids = body.get("survey_ids")
        analysis_type = body.get("analysis_type")  # currently unused
        sample_size = body.get("sample_size")
        selected_variables = body.get("selected_variables")

        if not survey_ids:
            raise HTTPException(status_code=400, detail="survey_ids is required")
        if selected_variables is None:
            raise HTTPException(status_code=400, detail="selected_variables is required")

        # Normalize survey_ids to a list of ints
        if isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid and str(sid).strip()]
        elif isinstance(survey_ids, list):
            try:
                survey_ids_list = [int(sid) for sid in survey_ids]
            except Exception:
                raise HTTPException(status_code=400, detail="survey_ids must be integers")
        else:
            try:
                survey_ids_list = [int(survey_ids)]
            except Exception:
                raise HTTPException(status_code=400, detail="survey_ids must be integers")

        # Normalize selected_variables to list
        if isinstance(selected_variables, str):
            # Allow stringified JSON array for backward compatibility
            import json as _json
            try:
                selected_variables = _json.loads(selected_variables)
            except Exception:
                selected_variables = []
        elif not isinstance(selected_variables, list):
            selected_variables = []

        # Optional passthroughs (not yet used in computation)
        breakout_name = body.get("breakout_name")
        participant_ids = body.get("participant_ids")
        if isinstance(participant_ids, str):
            participant_ids = [pid for pid in participant_ids.split(",") if pid and str(pid).strip()]
        elif isinstance(participant_ids, list):
            participant_ids = participant_ids
        else:
            participant_ids = []

        print(f"participant_ids: {len(participant_ids)}")
        print(f"sample_size: {sample_size}")

        ranking_data = compute_ranking_data(
            survey_ids_list,
            selected_variables,
            participant_ids,
            breakout_name,
            sample_size
        )
        return ranking_data

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/get_demotable")
async def get_demotable(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        # Expect JSON body from client
        try:
            body = await request.json()
        except Exception:
            body = {}

        survey_ids = body.get("survey_ids")
        analysis_type = body.get("analysis_type")  # currently unused
        sample_size = body.get("sample_size")
        selected_variables = body.get("selected_variables")

        if not survey_ids:
            raise HTTPException(status_code=400, detail="survey_ids is required")
        if selected_variables is None:
            raise HTTPException(status_code=400, detail="selected_variables is required")

        # Normalize survey_ids to a list of ints
        if isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid and str(sid).strip()]
        elif isinstance(survey_ids, list):
            try:
                survey_ids_list = [int(sid) for sid in survey_ids]
            except Exception:
                raise HTTPException(status_code=400, detail="survey_ids must be integers")
        else:
            try:
                survey_ids_list = [int(survey_ids)]
            except Exception:
                raise HTTPException(status_code=400, detail="survey_ids must be integers")

        # Normalize selected_variables to list
        if isinstance(selected_variables, str):
            # Allow stringified JSON array for backward compatibility
            import json as _json
            try:
                selected_variables = _json.loads(selected_variables)
            except Exception:
                selected_variables = []
        elif not isinstance(selected_variables, list):
            selected_variables = []

        # Optional passthroughs (not yet used in computation)
        breakout_name = body.get("breakout_name")
        participant_ids = body.get("participant_ids")
        if isinstance(participant_ids, str):
            participant_ids = [pid for pid in participant_ids.split(",") if pid and str(pid).strip()]
        elif isinstance(participant_ids, list):
            participant_ids = participant_ids
        else:
            participant_ids = []

        print(f"participant_ids: {len(participant_ids)}")
        print(f"sample_size: {sample_size}")

        demotable_data = compute_demotable_data(
            survey_ids_list,
            selected_variables,
            participant_ids,
            breakout_name,
            sample_size
        )
        return demotable_data

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/get_average")
async def get_average(
    request: Request,
    db: Session = Depends(get_db)
):
    try:
        # Expect JSON body from client
        try:
            body = await request.json()
        except Exception:
            body = {}

        survey_ids = body.get("survey_ids")
        sample_size = body.get("sample_size")
        selected_variables = body.get("selected_variables")
        increase_percent = body.get("increase_percent")
        pairwise_computation = body.get("pairwise_computation")
        n_statements = body.get("n_statements")
        
        # Convert n_statements to int if provided
        if n_statements is not None:
            try:
                n_statements = int(n_statements)
            except (ValueError, TypeError):
                n_statements = None

        if not survey_ids:
            raise HTTPException(status_code=400, detail="survey_ids is required")
        if selected_variables is None:
            raise HTTPException(status_code=400, detail="selected_variables is required")

        # Normalize survey_ids to a list of ints
        if isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid and str(sid).strip()]
        elif isinstance(survey_ids, list):
            try:
                survey_ids_list = [int(sid) for sid in survey_ids]
            except Exception:
                raise HTTPException(status_code=400, detail="survey_ids must be integers")
        else:
            try:
                survey_ids_list = [int(survey_ids)]
            except Exception:
                raise HTTPException(status_code=400, detail="survey_ids must be integers")

        # Normalize selected_variables to list
        if isinstance(selected_variables, str):
            # Allow stringified JSON array for backward compatibility
            import json as _json
            try:
                selected_variables = _json.loads(selected_variables)
            except Exception:
                selected_variables = []
        elif not isinstance(selected_variables, list):
            selected_variables = []

        # Optional passthroughs (not yet used in computation)
        breakout_name = body.get("breakout_name")
        participant_ids = body.get("participant_ids")
        if isinstance(participant_ids, str):
            participant_ids = [pid for pid in participant_ids.split(",") if pid and str(pid).strip()]
        elif isinstance(participant_ids, list):
            participant_ids = participant_ids
        else:
            participant_ids = []

        print(f"participant_ids: {len(participant_ids)}")
        print(f"sample_size: {sample_size}")

        average_data = compute_average_data(
            survey_ids_list,
            selected_variables,
            pairwise_computation,
            n_statements,
            participant_ids,
            breakout_name,
            sample_size,
            increase_percent
        )
        return average_data

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


class GetRawDataRequest(BaseModel):
    survey_ids: str
    selected_variables: List[dict] = []
    selected_demographics: List[dict] = []
    useZScore: bool = False
    fillNull: bool = False
    removeNull: bool = False
    algorithm: Optional[str] = None
    init: Optional[str] = None
    maxClusters: Optional[int] = None
    minClusters: Optional[int] = None
    maxIter: Optional[int] = None
    randomState: Optional[str] = None
    trialName: Optional[str] = None
    finalClusters: Optional[int] = None
    hasClusterAssignment: Optional[bool] = False
    clusterAssignmentPairs: Optional[dict] = None

@app.post("/get_raw_data")
async def get_raw_data(
    request_data: GetRawDataRequest,
    db: Session = Depends(get_db)
):
    try:
        survey_ids = request_data.survey_ids
        selected_variables = request_data.selected_variables
        selected_demographics = request_data.selected_demographics
        use_zscore = request_data.useZScore
        algorithm = request_data.algorithm
        fill_null = request_data.fillNull
        remove_null = request_data.removeNull
        init = request_data.init
        max_clusters = request_data.maxClusters
        min_clusters = request_data.minClusters
        max_iter = request_data.maxIter
        random_state = request_data.randomState
        trial_name = request_data.trialName
        has_cluster_assignment = request_data.hasClusterAssignment
        cluster_assignment_pairs = request_data.clusterAssignmentPairs
        if survey_ids is None:
            return {"status": "survey_ids required"}
        # Support both single and comma-separated multiple survey_ids
        if isinstance(survey_ids, str):
            survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid.strip()]
        else:
            survey_ids_list = [int(survey_ids)]
        # Use the helper to get filtered and zscore-matched data
        # Pass all new parameters to downstream logic as needed
        records = get_matched_data(
            survey_ids_list,
            selected_variables,
            use_zscore,
            fill_null,
            remove_null,
            use_min_max=False,
        )
        if records:
            # Convert ObjectId to string and return as JSON
            for rec in records:
                if "_id" in rec:
                    rec["_id"] = str(rec["_id"])
            
            # Calculate sample size per selected variable
            variable_sample_sizes = {}
            if selected_variables:
                for var_info in selected_variables:
                    var_name = var_info.get('variable')
                    if var_name:
                        count = 0
                        for rec in records:
                            value = rec.get('data', {}).get(var_name)
                            
                            # Count logic based on fill_null and remove_null parameters
                            if value is not None:
                                # Always count non-null values
                                count += 1
                            elif value is None and fill_null:
                                # If fill_null is True, null values are replaced with '-', so count them
                                count += 1
                            # If value is None and remove_null is True, don't count (nulls are removed)
                            # If value is None and neither fill_null nor remove_null, don't count
                        
                        variable_sample_sizes[var_name] = count
            
            # return {"status": "success", "data": records, "sample_size": len(records)}
        else:
            return {"status": "no_variables"}

        if has_cluster_assignment:
            # Add cluster assignments to each record
            for record in records:
                participant_id = record.get('participant_id')
                if participant_id and cluster_assignment_pairs:
                    cluster_value = cluster_assignment_pairs.get(participant_id)
                    if cluster_value:
                        record['cluster_key'] = cluster_value

        computed_silhouette = run_silhouette_analysis(
            records,
            use_zscore,
            algorithm,
            init,
            max_clusters,
            min_clusters,
            max_iter,
            random_state,
            fill_null,
            remove_null
        )
        
        # Get demographic data and calculate per-cluster demographics
        per_cluster_demographics = {}
        if selected_demographics and computed_silhouette.get("cluster_metrics"):
            demographic_records = get_demographic_data(survey_ids_list, selected_demographics)
            per_cluster_demographics = calculate_per_cluster_demographics(
                demographic_records, 
                computed_silhouette.get("cluster_metrics", []),
                selected_demographics
            )
        return {
            "status": "success", 
            "sample_size": len(records), 
            "variable_sample_sizes": variable_sample_sizes,
            "silhouette_result": computed_silhouette,
            "per_cluster_demographics": per_cluster_demographics
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/path_analysis")
@limiter.limit("500/minute")
async def path_analysis(request: Request, db: Session = Depends(get_db)):
    """
    Path analysis endpoint

    Computes path regressions across grouped variables selected by the client.

    Flow (if groups exist):
    - functional -> engagement (group averages)
    - engagement -> reward (group averages)
    - reward -> spend (group averages) [only if any variables are selected with selection_mode "spend_data"/"spend"]

    Additional analysis (regressionV2, only if spend exists):
    - Regress spend group averages on functional group averages using standardized coefficients.
    - Computes the impact on spend (ΔY) for a user-specified percentage change in each functional group.

    Query parameters:
    - survey_ids: string | Optional. Single id or comma-separated list. If omitted, the service attempts to infer available survey ids.
    - selected_variables: JSON string | Required. Array of variable objects with at least { variable, group, selection_mode }. The group must be non-empty/"UNGROUPED" to be used. Supported selection_mode: "functional", "engagement", "reward", and "spend_data" (or "spend").
    - breakouts: JSON string | Optional. Array of breakout/filter objects to filter participants. Each object should have { type: "breakout"|"filter", id: number, selected_index?: number[] }. Breakouts use AND logic (participants must match all criteria).
    - useZScore: boolean-like | Optional. If true, main regressions use z-scores for beta; raw scores are still used for p-values and standard deviations.
    - change_pct or changePct: number | Optional. Percentage change for regressionV2 impact. Accepts 0–1 (fraction) or 0–100 (percent). Default 0.10 (10%). Clamped to a maximum of 0.5 (50%).
    - invert_spend or invertSpend: boolean-like | Optional. If true, spend values are inverted on the survey scale (default 1-5, i.e. 1->5, 2->4, ...), and an inverted-spend V2 regression is returned.

    Returns:
    - status: "success" on success.
    - survey_id: list of survey ids used.
    - regressions: list of base regression links with betas/p-values at group level (functional->engagement, engagement->reward, and reward->spend if present).
    - grouped_regressions: formatted results including per-predictor item betas and group std deviations, suitable for path diagrams.
    - raw_score_std_dev: mapping of variable column to raw-score standard deviation (computed from original raw data where possible).
    - zscore: boolean indicating whether z-scores were used for beta computation in base regressions.
    - regressionV2: null or object present only if spend exists. Contains:
        - version: "V2"
        - description: summary
        - change_pct: fraction used (e.g., 0.10 for 10%)
        - groups: per spend outcome group, standardized betas for functional group averages, raw SDs for X/Y, and ΔY for the specified change_pct.
    - regressionV2Inverted: null or object present when spend exists. Same shape as regressionV2, computed against inverted spend values.
    - regressionV2Active: active V2 payload for UI toggle behavior (equals regressionV2Inverted when invert_spend=true, otherwise regressionV2).

    Notes:
    - Only variables with a valid group assignment are used. Variables assigned to "UNGROUPED" are ignored.
    - Standard deviations are computed from raw scores when available; betas for regressionV2 are standardized.
    - If no spend variables are selected, reward->spend and regressionV2 are skipped.
    """
    try:
        # Parse params
        survey_ids = request.query_params.get("survey_ids")
        selected_variables_raw = request.query_params.get("selected_variables")
        use_zscore_param = request.query_params.get("useZScore", "false")
        invert_spend_param = request.query_params.get("invert_spend", request.query_params.get("invertSpend", "false"))

        if not selected_variables_raw:
            raise HTTPException(status_code=400, detail="selected_variables is required")

        # Support single or comma-separated survey_ids; if missing, use all available
        survey_ids_list = []
        if survey_ids:
            if isinstance(survey_ids, str):
                survey_ids_list = [int(sid) for sid in survey_ids.split(",") if sid.strip()]
            else:
                try:
                    survey_ids_list = [int(survey_ids)]
                except Exception:
                    survey_ids_list = []
        if not survey_ids_list:
            try:
                all_docs = AdvancedRawDataRecord.find({}, {"survey_id": 1})
                found_ids = set()
                for d in all_docs:
                    sid = d.get("survey_id")
                    if sid is not None:
                        try:
                            found_ids.add(int(sid))
                        except Exception:
                            continue
                survey_ids_list = sorted(list(found_ids))
            except Exception:
                survey_ids_list = []
        if not survey_ids_list:
            raise HTTPException(status_code=400, detail="No survey_ids provided and none could be inferred")

        try:
            selected_variables = json.loads(selected_variables_raw)
            if not isinstance(selected_variables, list):
                raise ValueError("selected_variables must be a list")
        except json.JSONDecodeError as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON in selected_variables: {str(e)}")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid selected_variables format: {str(e)}")

        use_zscore = str(use_zscore_param).lower() in ("1", "true", "yes")
        invert_spend = str(invert_spend_param).lower() in ("1", "true", "yes")

        # Parse breakouts parameter
        breakouts_raw = request.query_params.get("breakouts")
        breakouts = []
        if breakouts_raw:
            try:
                breakouts = json.loads(breakouts_raw)
                if not isinstance(breakouts, list):
                    breakouts = []
            except json.JSONDecodeError:
                breakouts = []

        # Get filtered participant IDs based on breakouts
        filtered_participant_ids = None
        if breakouts:
            try:
                filtered_participant_ids = get_filtered_participant_ids(survey_ids_list, breakouts, db)
            except Exception as e:
                import traceback
                traceback.print_exc()
                # Log error but continue with all participants
                logger.warning(f"Error filtering by breakouts: {str(e)}")
                filtered_participant_ids = None

        # Optional: user-defined percentage change for Regression V2
        change_pct_param = request.query_params.get("change_pct") or request.query_params.get("changePct")
        def _parse_change_pct(raw_val):
            try:
                v = float(raw_val)
            except Exception:
                return 0.10
            # Support both 0-1 and 0-100 inputs
            # Values >= 1.0 are treated as percentages (e.g., 1% = 1, 10% = 10)
            # Values < 1.0 are treated as decimals (e.g., 0.01 = 1%, 0.1 = 10%)
            if v >= 1.0:
                v = v / 100.0
            # Clamp between 0 and 0.5 (0% to 50%)
            v = max(0.0, min(0.5, v))
            return v
        change_pct_user = _parse_change_pct(change_pct_param) if change_pct_param is not None else 0.10

        # Build quick lookup: variable label -> (selection_mode, group_name)
        var_meta = {}
        for item in selected_variables or []:
            var_name = item.get("variable")
            if not var_name:
                continue
            selection_mode = item.get("selection_mode") or item.get("selectionMode")
            group_name = item.get("group")
            
            # Only include variables that have a valid group assignment
            if not group_name or group_name == "UNGROUPED" or group_name.strip() == "":
                continue
            # Map spend selection
            if str(selection_mode).lower() in ("spend_data", "spend"):
                src = "spend"
            else:
                src = selection_mode
            if src not in ("reward", "engagement", "functional", "spend"):
                continue
            var_meta[var_name] = {"source": src, "group": group_name}

        if not var_meta:
            raise HTTPException(status_code=400, detail="No valid selected variables with group assignments")

        # Fetch matched data from advanced raw store (already handles raw vs z-score selection)
        
        records = get_matched_data(
            survey_ids_list,
            selected_variables,
            use_zscore,
            fill_null=False,
            remove_null=False,
            use_min_max=False,
        )
        
        # Filter records by participant IDs if breakouts were provided
        original_record_count = len(records) if records else 0
        if filtered_participant_ids is not None and records:
            logger.info(f"path_analysis - Applying breakout filters: {len(filtered_participant_ids)} participant IDs from filter criteria")
            logger.info(f"path_analysis - Original record count before filtering: {original_record_count}")
            
            # Convert participant_ids to set for faster lookup
            participant_ids_set = set(str(pid) for pid in filtered_participant_ids)
            
            # Filter records to only include matching participants
            filtered_records = []
            for rec in records:
                participant_id = rec.get("participant_id")
                # Convert to string for comparison
                if participant_id and str(participant_id) in participant_ids_set:
                    filtered_records.append(rec)
            
            records = filtered_records
            filtered_count = len(records)
            
            # Log filtering result with detailed information
            logger.info(f"path_analysis - Filtering complete: {filtered_count} participants after filtering (from {original_record_count} original, {len(filtered_participant_ids)} in filter criteria)")
            
            if filtered_count == 0:
                logger.warning(f"path_analysis - WARNING: All records filtered out! Original: {original_record_count}, Filter criteria: {len(filtered_participant_ids)}")
            elif filtered_count < original_record_count:
                reduction_pct = ((original_record_count - filtered_count) / original_record_count * 100) if original_record_count > 0 else 0
                logger.info(f"path_analysis - Records reduced by {reduction_pct:.1f}% ({original_record_count - filtered_count} participants filtered out)")
        else:
            if breakouts:
                logger.info(f"path_analysis - Breakouts provided but no filtering applied (all breakouts had id=0 or were invalid). Using all {original_record_count} participants.")
            else:
                logger.info(f"path_analysis - No breakouts provided. Using all {original_record_count} participants.")
        
        if not records:
            return {"status": "no_variables", "message": "No data found for the selected variables and survey IDs"}
        
        # Validate minimum data requirements for regression analysis
        if len(records) < 3:
            return {
                "status": "insufficient_data", 
                "message": f"Insufficient data for regression analysis. Found {len(records)} participants, minimum 3 required."
            }
            
        # Get raw records only if we need them for standard deviation calculations
        # and if the main records are already z-scores
        raw_records = []
        if use_zscore:
            try:
                # Only fetch raw data if we're using z-scores for the main analysis
                raw_records = get_matched_data(
                    survey_ids_list,
                    selected_variables,
                    use_zscore=False,  # Force raw scores for std dev calculations
                    fill_null=False,
                    remove_null=False,
                    use_min_max=False,
                )
            except Exception as e:
                import traceback
                traceback.print_exc()
                # Fallback to using the main records
                raw_records = records
        else:
            # If we're already using raw data, no need to fetch again
            raw_records = records
        
        # Also filter raw_records if they exist and breakouts were provided
        original_raw_count = len(raw_records) if raw_records else 0
        if filtered_participant_ids is not None and raw_records:
            participant_ids_set = set(str(pid) for pid in filtered_participant_ids)
            filtered_raw_records = []
            for rec in raw_records:
                participant_id = rec.get("participant_id")
                if participant_id and str(participant_id) in participant_ids_set:
                    filtered_raw_records.append(rec)
            raw_records = filtered_raw_records
            logger.info(f"path_analysis - Raw records filtered: {len(raw_records)} participants (from {original_raw_count} original)")

        # Build raw_participant_records from raw_records for standard deviation calculations
        raw_participant_records = []
        
        for rec in raw_records:
            participant_id = rec.get("participant_id")
            data_map = rec.get("data", {}) or {}
            sources = {"reward": [], "engagement": [], "functional": [], "spend": []}
            
            # Only process variables that are in our valid var_meta (have group assignments)
            for var_name, score in data_map.items():
                meta = var_meta.get(var_name)
                if not meta:
                    continue  # Skip variables not assigned to groups
                    
                source_name = meta["source"]
                group_name = meta["group"]
                
                # Double-check that group_name is valid
                if not group_name or group_name == "UNGROUPED" or group_name.strip() == "":
                    continue
                    
                try:
                    if isinstance(score, str):
                        score_val = float(score)
                    else:
                        score_val = float(score) if score is not None else None
                except Exception:
                    continue
                if score_val is None:
                    continue
                sources[source_name].append({
                    "group_name": group_name,
                    "variable_name": var_name,
                    "score": score_val
                })
            
            # Only add participant if they have valid grouped variables
            path_variables = []
            for source_key, items in sources.items():
                if items:  # Only include sources that have valid grouped variables
                    path_variables.append({"source": source_key, "data": items})
            
            if path_variables:  # Only add participant if they have any valid grouped variables
                raw_participant_records.append({
                    "participant_id": participant_id,
                    "path_variables": path_variables
                })
        
       

        # Build participant_records compatible with compute_mean_scores() expected schema
        participant_records = []
        for rec in records:
            participant_id = rec.get("participant_id")
            data_map = rec.get("data", {}) or {}
            sources = {"reward": [], "engagement": [], "functional": [], "spend": []}
            
            # Only process variables that are in our valid var_meta (have group assignments)
            for var_name, score in data_map.items():
                meta = var_meta.get(var_name)
                if not meta:
                    continue  # Skip variables not assigned to groups
                    
                source_name = meta["source"]
                group_name = meta["group"]
                
                # Double-check that group_name is valid
                if not group_name or group_name == "UNGROUPED" or group_name.strip() == "":
                    continue
                    
                try:
                    if isinstance(score, str):
                        score_val = float(score)
                    else:
                        score_val = float(score) if score is not None else None
                except Exception:
                    continue
                if score_val is None:
                    continue
                sources[source_name].append({
                    "group_name": group_name,
                    "variable_name": var_name,
                    "score": score_val
                })
            
            # Only add participant if they have valid grouped variables
            path_variables = []
            for source_key, items in sources.items():
                if items:  # Only include sources that have valid grouped variables
                    path_variables.append({"source": source_key, "data": items})
            
            if path_variables:  # Only add participant if they have any valid grouped variables
                participant_records.append({
                    "participant_id": participant_id,
                    "path_variables": path_variables
                })
        if not participant_records:
            raise HTTPException(status_code=404, detail="No participant records composed for path analysis")

        # Compute long df and pivot
        df = compute_mean_scores(participant_records)
        
        if df.empty:
            raise HTTPException(status_code=400, detail="Insufficient data to compute path analysis")

        # Pivot and groups map
        def pivot_scores_new(df_in):
            df_in = df_in.copy()
            df_in['variable_full'] = df_in['group_name'] + ": " + df_in['variable_name']
            
            # Use pivot_table to handle duplicates automatically
            pivoted = df_in.pivot_table(index='participant_id', columns='variable_full', values='score', aggfunc='mean')
            reward_cols = df_in[df_in['source'] == 'reward']['variable_full'].unique().tolist()
            engagement_cols = df_in[df_in['source'] == 'engagement']['variable_full'].unique().tolist()
            functional_cols = df_in[df_in['source'] == 'functional']['variable_full'].unique().tolist()
            spend_cols = df_in[df_in['source'] == 'spend']['variable_full'].unique().tolist()
            reward_cols = [c for c in reward_cols if c in pivoted.columns]
            engagement_cols = [c for c in engagement_cols if c in pivoted.columns]
            functional_cols = [c for c in functional_cols if c in pivoted.columns]
            spend_cols = [c for c in spend_cols if c in pivoted.columns]
            groups_map = {}
            for src in ['reward', 'engagement', 'functional', 'spend']:
                sub = df_in[df_in['source'] == src]
                mapping = {}
                for gname, subdf in sub.groupby('group_name'):
                    cols = [c for c in subdf['variable_full'].unique().tolist() if c in pivoted.columns]
                    if cols:
                        mapping[gname] = cols
                groups_map[src] = mapping
            return pivoted, reward_cols, engagement_cols, functional_cols, spend_cols, groups_map

        df_pivoted, reward_cols, engagement_cols, functional_cols, spend_cols, groups_map = pivot_scores_new(df)

        # Build a raw pivot (always from raw scores) for std dev and p-value calculations
        # This is CRITICAL for correct standard deviation and p-value calculations
        df_raw_pivoted = None
        df_aug_raw = None
        try:
            if len(raw_participant_records) == 0:
                df_raw_pivoted = None
            elif raw_records == records:
                # If raw_records is the same as records, reuse the already computed pivot
                df_raw_pivoted = df_pivoted
            else:
                # Only compute if we have different raw data
                df_raw = compute_mean_scores(raw_participant_records)
                if df_raw is not None and not df_raw.empty:
                    tmp_pivot, _, _, _, _, _ = pivot_scores_new(df_raw)
                    df_raw_pivoted = tmp_pivot
            # If we have a raw pivot, compute group average columns on it so it aligns with df_aug
            if df_raw_pivoted is not None and not df_raw_pivoted.empty:
                df_aug_raw = df_raw_pivoted.copy()
                for src, gmap in groups_map.items():
                    for gname, cols in gmap.items():
                        if not cols:
                            continue
                        # Only include columns that exist in raw pivot
                        cols_exist = [c for c in cols if c in df_raw_pivoted.columns]
                        if cols_exist:
                            avg_col = f"{gname}"
                            df_aug_raw[avg_col] = df_raw_pivoted[cols_exist].mean(axis=1, skipna=True)
        except Exception as e:
            df_raw_pivoted = None
            df_aug_raw = None

        # Build helper: map source/group -> attribute names (selected variables in that group)
        def _attr_name(col_name: str) -> str:
            if isinstance(col_name, str) and ':' in col_name:
                return col_name.split(':', 1)[1].strip()
            return str(col_name)
        group_to_attrs = {
            src: {gname: [_attr_name(c) for c in cols] for gname, cols in gmap.items()}
            for src, gmap in groups_map.items()
        }

        # Compute group averages
        df_aug = df_pivoted.copy()
        reward_avg_cols, engagement_avg_cols, functional_avg_cols, spend_avg_cols = [], [], [], []
        for src, gmap in groups_map.items():
            for gname, cols in gmap.items():
                if not cols:
                    continue
                avg_col = f"{gname}"
                df_aug[avg_col] = df_pivoted[cols].mean(axis=1, skipna=True)
                if src == 'reward':
                    reward_avg_cols.append(avg_col)
                elif src == 'engagement':
                    engagement_avg_cols.append(avg_col)
                elif src == 'functional':
                    functional_avg_cols.append(avg_col)
                elif src == 'spend':
                    spend_avg_cols.append(avg_col)

        # Regression runner (beta optionally z-scored; p-values/std dev always from raw)
        def run_multi(df_in, source_cols, target_cols, use_z):
            if not source_cols or not target_cols:
                return []
            res = run_multiple_regression(
                df_in,
                source_cols,
                target_cols,
                reward_cols + reward_avg_cols,
                engagement_cols + engagement_avg_cols,
                functional_cols + functional_avg_cols,
                spend_cols + spend_avg_cols,
                use_zscore=use_z,
                df_for_pvals=df_aug_raw if df_aug_raw is not None else df_in,
            )
            return res

        fn_to_en_groups = run_multi(df_aug, functional_avg_cols, engagement_avg_cols, use_zscore)
        en_to_re_groups = run_multi(df_aug, engagement_avg_cols, reward_avg_cols, use_zscore)
        # Optional: reward -> spend if spend exists
        re_to_sp_groups = []
        if spend_avg_cols:
            re_to_sp_groups = run_multi(df_aug, reward_avg_cols, spend_avg_cols, use_zscore)
        

        base_group_results = fn_to_en_groups + en_to_re_groups + re_to_sp_groups 
        
        
        # If no group results, create basic structure from available groups
        if not base_group_results:
            base_group_results = []
            
            # Create basic results for each group combination
            for pred_src in ['functional', 'engagement']:
                for out_src in ['engagement', 'reward', 'functional']:
                    if pred_src == out_src:
                        continue
                    
                    pred_groups = groups_map.get(pred_src, {}).keys()
                    out_groups = groups_map.get(out_src, {}).keys()
                    
                    for pred_group in pred_groups:
                        for out_group in out_groups:
                            # Create a basic result structure
                            basic_result = {
                                'predictor': pred_group,
                                'outcome': out_group,
                                'predictor_source': pred_src,
                                'outcome_source': out_src,
                                'beta': 0.0,  # Default beta
                                'p_value': 1.0,  # Default p-value
                                'std_dev_predictor': 0.0,
                                'std_dev_outcome': 0.0
                            }
                            base_group_results.append(basic_result)
        
        grouped_results = group_regression_by_group_name(base_group_results)
        
        # Remove any UNGROUPED links
        grouped_results = [
            gr for gr in grouped_results
            if gr.get('Predictor Variable') != 'UNGROUPED' and gr.get('Outcome Variable') != 'UNGROUPED'
        ]

        # Build the grouped results structure matching the Flask implementation
        grouped_results = []
        
        for gr in base_group_results:
            pred_group = gr.get('predictor')
            out_group = gr.get('outcome')
            pred_src = gr.get('predictor_source')
            out_src = gr.get('outcome_source')
            
            if not pred_group or not out_group:
                continue
            
            # Get the beta and p-value from the regression result
            group_beta = gr.get('beta', 0.0)
            p_exact = gr.get('p_value', 1.0)
            # Format p-value: display ".001" if < 0.001; otherwise 3 decimal places
            p_exact = float(p_exact) if p_exact is not None else 1.0
            if p_exact < 0.001:
                p_display = ".001"
            else:
                p_display = f"{p_exact:.3f}"
            
            # Get predictor group's attribute names and compute individual betas
            pred_cols = groups_map.get(pred_src, {}).get(pred_group, []) or []
            
            per_item = []
            
            # Get the outcome group's average column
            y_col = f"{out_group} (AVG)"
            if y_col not in df_aug.columns:
                # Try without (AVG) suffix
                y_col = out_group
                if y_col not in df_aug.columns:
                    continue
            
            for x_col in pred_cols:
                # Extract attribute name after ':' if present
                if isinstance(x_col, str) and ':' in x_col:
                    _, attr_name = x_col.split(':', 1)
                    attr_name = attr_name.strip()
                else:
                    attr_name = str(x_col)
                
                # Compute individual beta for this predictor variable
                try:
                    # Drop rows with NA for this pair
                    regression_data = df_aug[[x_col, y_col]].dropna()
                    
                    if regression_data.shape[0] < 3:
                        # Not enough data points for a reliable fit
                        if group_beta is not None and not np.isnan(group_beta):
                            individual_beta = group_beta
                        else:
                            individual_beta = 0.0  # Fallback to zero if group beta is invalid
                    else:
                        X_raw = regression_data[[x_col]].values
                        y_raw = regression_data[y_col].values
                        
                        # Fit raw model first
                        model_raw = LinearRegression().fit(X_raw, y_raw)
                        raw_coef = float(model_raw.coef_[0])
                        
                        # Standardization using sample standard deviations
                        # Ensure data types are consistent before calculations
                        X_raw = X_raw.astype(np.float64)
                        y_raw = y_raw.astype(np.float64)
                        
                        x_std = float(np.std(X_raw[:, 0], ddof=1))
                        y_std = float(np.std(y_raw, ddof=1))
                        
                        if x_std == 0 or y_std == 0:
                            # Handle division by zero case
                            if group_beta is not None and not np.isnan(group_beta):
                                individual_beta = group_beta
                            else:
                                individual_beta = 0.0  # Fallback to zero if group beta is invalid
                        else:
                            if use_zscore:
                                # Data is already standardized from get_matched_data, so we can use raw coefficients directly
                                # The raw coefficients from standardized data ARE the standardized coefficients
                                individual_beta = raw_coef
                            else:
                                # For raw coefficients, use the raw coefficient directly
                                individual_beta = raw_coef
                            
                            individual_beta = round(individual_beta, 3)
                except Exception as e:
                    # Fallback to group beta if individual computation fails
                    individual_beta = group_beta
                
                per_item.append({
                    'var_name': attr_name,
                    'beta': individual_beta
                })
            
            # Get outcome group's attribute names for the Outcome Variable Name field
            out_cols = groups_map.get(out_src, {}).get(out_group, []) or []
            outcome_variables = []
            for out_col in out_cols:
                # Extract attribute name after ':' if present
                if isinstance(out_col, str) and ':' in out_col:
                    _, attr_name = out_col.split(':', 1)
                    attr_name = attr_name.strip()
                else:
                    attr_name = str(out_col)
                outcome_variables.append({
                    'var_name': attr_name
                })
            
            # Compute standard deviations for predictor and outcome groups
            pred_std_dev = 0.0
            out_std_dev = 0.0
            
            try:
                # CRITICAL FIX: Always use raw data for standard deviation calculations
                # This ensures std devs are not computed from z-scores
                if df_raw_pivoted is not None and not df_raw_pivoted.empty:
                    pivot_for_std = df_raw_pivoted
                else:
                    pivot_for_std = df_pivoted
                
                # Get predictor group columns and compute their standard deviation
                pred_cols = groups_map.get(pred_src, {}).get(pred_group, []) or []
                if pred_cols:
                    # Map column names from z-score format to raw format if needed
                    pred_cols_exist = []
                    for col in pred_cols:
                        if col in pivot_for_std.columns:
                            pred_cols_exist.append(col)
                        else:
                            # Try to find the raw equivalent
                            raw_col = col.replace(' (AVG)', '')  # Remove (AVG) suffix if present
                            if raw_col in pivot_for_std.columns:
                                pred_cols_exist.append(raw_col)
                    
                    if pred_cols_exist:
                        pred_data = pivot_for_std[pred_cols_exist].values.flatten()
                        pred_data = pred_data[~np.isnan(pred_data)]  # Remove NaN values
                        if len(pred_data) > 1:
                            pred_std_dev = float(np.std(pred_data, ddof=1))
                
                # Get outcome group columns and compute their standard deviation
                out_cols = groups_map.get(out_src, {}).get(out_group, []) or []
                if out_cols:
                    # Map column names from z-score format to raw format if needed
                    out_cols_exist = []
                    for col in out_cols:
                        if col in pivot_for_std.columns:
                            out_cols_exist.append(col)
                    
                    if out_cols_exist:
                        out_data = pivot_for_std[out_cols_exist].values.flatten()
                        out_data = out_data[~np.isnan(out_data)]  # Remove NaN values
                        if len(out_data) > 1:
                            out_std_dev = float(np.std(out_data, ddof=1))
                        
            except Exception as e:
                pred_std_dev = 0.0
                out_std_dev = 0.0
            
            grouped_results.append({
                'Predictor Variable': pred_group,
                'Outcome Variable': out_group,
                'Predictor Group Name': pred_src,
                'Outcome Group Name': out_src,
                'Predictor Variable Name': per_item,
                'Outcome Variable Name': outcome_variables,
                'Significance': 'SIGNIFICANT' if p_exact < 0.05 else 'NON-SIGNIFICANT',
                'Standardised Beta (β)': group_beta,
                'Std. Deviation Predictor (σ)': round(pred_std_dev, 4),
                'Std. Deviation Outcome (σ)': round(out_std_dev, 4),
                'p-value': p_display,
                'p-value_display': p_exact
            })
        
        # Calculate Max Transformed values for all standardized coefficients
        # Include ALL results (significant or not) in the calculation
        
        # Collect all standardized coefficients from ALL results
        all_standardized_coeffs = []
        for result in grouped_results:
            beta_val = result.get('Standardised Beta (β)', 0.0)
            if isinstance(beta_val, (int, float)):
                all_standardized_coeffs.append(float(beta_val))
        
        if all_standardized_coeffs:
            min_coef = min(all_standardized_coeffs)
            max_coef = max(all_standardized_coeffs)
            desiredMin = 80
            desiredMax = 99
            
            # Calculate max_transformed for each result (regardless of significance)
            for result in grouped_results:
                beta_val = result.get('Standardised Beta (β)', 0.0)
                if isinstance(beta_val, (int, float)):
                    if max_coef != min_coef:
                        # Apply the Max Transformed formula
                        max_transformed = ((beta_val - min_coef) / (max_coef - min_coef)) * (desiredMax - desiredMin) + desiredMin
                        result['max_transformed'] = round(float(max_transformed), 0)
                    else:
                        # All coefficients are the same, set to middle value
                        result['max_transformed'] = round((desiredMin + desiredMax) / 2, 0)
                else:
                    result['max_transformed'] = desiredMin  # Default value for invalid beta
        else:
            # Set all values to "-" if there are no coefficients
            for result in grouped_results:
                result['max_transformed'] = "-"

        # Calculate Max Transformed values for individual attributes
        # Include ALL individual betas from all groups
        
        # Collect all individual betas from ALL groups
        all_individual_betas = []
        for result in grouped_results:
            per_item = result.get('Predictor Variable Name', [])
            if isinstance(per_item, list):
                for item in per_item:
                    if isinstance(item, dict) and 'beta' in item:
                        beta_val = item['beta']
                        if isinstance(beta_val, (int, float)):
                            all_individual_betas.append(float(beta_val))
        
        if all_individual_betas:
            min_individual_coef = min(all_individual_betas)
            max_individual_coef = max(all_individual_betas)
            desiredMin = 80
            desiredMax = 99
            
            # Calculate max_transformed for each individual attribute (regardless of group significance)
            for result in grouped_results:
                per_item = result.get('Predictor Variable Name', [])
                if isinstance(per_item, list):
                    for item in per_item:
                        if isinstance(item, dict) and 'beta' in item:
                            beta_val = item['beta']
                            if isinstance(beta_val, (int, float)):
                                if max_individual_coef != min_individual_coef:
                                    # Apply the Max Transformed formula for individual attributes
                                    max_transformed = ((beta_val - min_individual_coef) / (max_individual_coef - min_individual_coef)) * (desiredMax - desiredMin) + desiredMin
                                    item['max_transformed'] = round(float(max_transformed), 0)
                                else:
                                    # All coefficients are the same, set to middle value
                                    item['max_transformed'] = round((desiredMin + desiredMax) / 2, 0)
                            else:
                                item['max_transformed'] = desiredMin
        else:
            # Set all individual items to "-" if there are no individual coefficients
            for result in grouped_results:
                per_item = result.get('Predictor Variable Name', [])
                if isinstance(per_item, list):
                    for item in per_item:
                        if isinstance(item, dict):
                            item['max_transformed'] = "-"

        # Hide super-influencer (attribute-level max_transformed) when only a single attribute exists
        for result in grouped_results:
            per_item = result.get('Predictor Variable Name', [])
            if isinstance(per_item, list):
                # Count only valid dict items
                num_attrs = sum(1 for it in per_item if isinstance(it, dict))
                if num_attrs <= 1:
                    for it in per_item:
                        if isinstance(it, dict):
                            # Use None so it becomes JSON null and can be hidden by UI
                            it['max_transformed'] = None

        # ✅ Calculate the raw score standard deviation from ORIGINAL raw data
        def calculate_raw_score_std_dev(participant_records):
            """Calculate raw score standard deviation for all variables from original raw scores"""
            all_scores = {}
            for record in participant_records:
                for path_var in record.get('path_variables', []):
                    source = path_var.get('source')
                    for item in path_var.get('data', []):
                        var_name = item.get('variable_name')
                        score = item.get('score')
                        if var_name and score is not None:
                            key = f"{source}:{var_name}"
                            if key not in all_scores:
                                all_scores[key] = []
                            all_scores[key].append(score)
            
            std_dev_dict = {}
            for var_key, scores in all_scores.items():
                if len(scores) > 1:
                    # Always use raw scores for standard deviation calculation
                    std_dev = np.std(scores, ddof=1)
                    std_dev_dict[var_key] = round(float(std_dev), 4)
                else:
                    std_dev_dict[var_key] = 0.0
            
            return std_dev_dict
        
        # Build raw participant records for standard deviation calculation
        raw_participant_records = []
        for rec in raw_records:
            participant_id = rec.get("participant_id")
            data_map = rec.get("data", {}) or {}
            sources = {"reward": [], "engagement": [], "functional": [], "spend": []}
            
            # Only process variables that are in our valid var_meta (have group assignments)
            for var_name, score in data_map.items():
                meta = var_meta.get(var_name)
                if not meta:
                    continue  # Skip variables not assigned to groups
                    
                source_name = meta["source"]
                group_name = meta["group"]
                
                # Double-check that group_name is valid
                if not group_name or group_name == "UNGROUPED" or group_name.strip() == "":
                    continue
                    
                try:
                    if isinstance(score, str):
                        score_val = float(score)
                    else:
                        score_val = float(score) if score is not None else None
                except Exception:
                    continue
                if score_val is None:
                    continue
                sources.setdefault(source_name, []).append({
                    "group_name": group_name,
                    "variable_name": var_name,
                    "score": score_val
                })
            
            # Only add participant if they have valid grouped variables
            path_variables = []
            for source_key, items in sources.items():
                if items:  # Only include sources that have valid grouped variables
                    path_variables.append({"source": source_key, "data": items})
            
            if path_variables:  # Only add participant if they have any valid grouped variables
                raw_participant_records.append({
                    "participant_id": participant_id,
                    "path_variables": path_variables
                })
        

        
        # CRITICAL FIX: Calculate standard deviations from RAW data, not z-score data
        raw_score_std_dev = {}
        try:
            # Use df_raw_pivoted for standard deviation calculations (raw scores)
            if df_raw_pivoted is not None and not df_raw_pivoted.empty:
                for col in df_raw_pivoted.columns:
                    values = df_raw_pivoted[col].dropna().values
                    if len(values) > 1:
                        std_dev = float(np.std(values, ddof=1))
                        raw_score_std_dev[col] = round(std_dev, 4)
                    else:
                        raw_score_std_dev[col] = 0.0
            else:
                # WARNING: Fallback to z-score data if raw data is not available
                # This may not be ideal as std devs from z-scores will be ~1.0
                for col in df_pivoted.columns:
                    values = df_pivoted[col].dropna().values
                    if len(values) > 1:
                        std_dev = float(np.std(values, ddof=1))
                        raw_score_std_dev[col] = round(std_dev, 4)
                    else:
                        raw_score_std_dev[col] = 0.0
        except Exception as e:
            raw_score_std_dev = {}
        

        
        # Std dev as dict (fallback for compatibility)
        try:
            std_dev_obj = {}
            all_scores = {}
            for r in records:
                for k, v in (r.get("data") or {}).items():
                    all_scores.setdefault(k, []).append(v)
            for var, vals in all_scores.items():
                s = pd.Series(vals, dtype='float64')
                std_dev_obj[var] = round(float(s.std(ddof=1)), 4) if len(s) > 0 else 0.0
        except Exception:
            std_dev_obj = {}

        # ---------------- Regression V2: Functional attributes -> Spend (optional) ----------------
        change_pct = change_pct_user  # user-defined (default 10%)

        def _invert_spend_columns(
            df_in: Optional[pd.DataFrame],
            spend_columns: List[str],
            min_score: float = 1.0,
            max_score: float = 5.0,
        ) -> Optional[pd.DataFrame]:
            if df_in is None or df_in.empty:
                return df_in
            df_out = df_in.copy()
            for col in spend_columns or []:
                if col in df_out.columns:
                    # Invert Likert-style spend scale (1->5, 2->4, ...).
                    df_out[col] = (min_score + max_score) - pd.to_numeric(df_out[col], errors='coerce')
            return df_out

        def _build_augmented_df(
            pivot_df: Optional[pd.DataFrame],
            src_groups_map: Dict[str, Dict[str, List[str]]]
        ) -> Optional[pd.DataFrame]:
            if pivot_df is None or pivot_df.empty:
                return pivot_df
            df_out = pivot_df.copy()
            for src, gmap in src_groups_map.items():
                for gname, cols in gmap.items():
                    cols_exist = [c for c in (cols or []) if c in df_out.columns]
                    if cols_exist:
                        df_out[gname] = df_out[cols_exist].mean(axis=1, skipna=True)
            return df_out

        def _compute_regression_v2(
            df_aug_target: Optional[pd.DataFrame],
            df_pivot_for_std_target: Optional[pd.DataFrame],
            description: str
        ):
            if not spend_avg_cols or not functional_cols:
                return None
            if df_aug_target is None or df_aug_target.empty:
                return {
                    'version': 'V2',
                    'description': description,
                    'change_pct': change_pct,
                    'groups': [],
                    'error': 'Insufficient data for V2 regression analysis'
                }
            if len(spend_avg_cols) == 0 or len(functional_cols) == 0 or df_aug_target.shape[0] < 3:
                return {
                    'version': 'V2',
                    'description': description,
                    'change_pct': change_pct,
                    'groups': [],
                    'error': 'Insufficient data for V2 regression analysis'
                }

            v2_groups = []

            # Helper to get raw SD for spend outcome group average
            def _compute_spend_group_sd_raw(group_name: str) -> float:
                try:
                    comp_cols = groups_map.get('spend', {}).get(group_name, []) or []
                    if not comp_cols:
                        return 0.0
                    if df_pivot_for_std_target is not None and not df_pivot_for_std_target.empty:
                        y_series = df_pivot_for_std_target[comp_cols].mean(axis=1, skipna=True)
                    elif df_pivoted is not None and not df_pivoted.empty:
                        y_series = df_pivoted[comp_cols].mean(axis=1, skipna=True)
                    else:
                        return 0.0
                    y_vals = y_series.dropna().values
                    if len(y_vals) > 1:
                        return float(np.std(y_vals, ddof=1))
                except Exception:
                    return 0.0
                return 0.0

            for y_col in spend_avg_cols:
                # Align X (all functional attribute columns) and Y (spend group avg column in df_aug)
                try:
                    cols_required = list(functional_avg_cols) + [y_col]
                    df_xy = df_aug_target[cols_required].dropna()
                except Exception:
                    df_xy = pd.DataFrame()

                if df_xy.empty or df_xy.shape[0] < 3:
                    v2_groups.append({
                        'outcome_group': y_col,
                        'results': [],
                        'attribute_results': []
                    })
                    continue

                X_mat = df_xy[functional_avg_cols].values
                y_vec = df_xy[y_col].values

                # Ensure data types are consistent before calculations
                X_mat = X_mat.astype(np.float64)
                y_vec = y_vec.astype(np.float64)

                # Standardize X and y using sample std dev (ddof=1)
                try:
                    x_means = np.mean(X_mat, axis=0)
                    x_stds = np.std(X_mat, axis=0, ddof=1)
                    # Avoid divide by zero
                    x_stds_safe = np.where(x_stds == 0, 1.0, x_stds)
                    X_std = (X_mat - x_means) / x_stds_safe

                    y_mean = float(np.mean(y_vec))
                    y_std = float(np.std(y_vec, ddof=1))
                    y_std_safe = y_std if y_std != 0 else 1.0
                    y_std_vec = (y_vec - y_mean) / y_std_safe

                    model_std = LinearRegression().fit(X_std, y_std_vec)
                    betas_std = model_std.coef_
                except Exception:
                    betas_std = np.zeros(len(functional_avg_cols))

                # Compute raw SDs for X and Y from raw data
                # Precompute outcome raw SD once per group
                out_sd_raw = 0.0
                try:
                    out_sd_raw = _compute_spend_group_sd_raw(y_col)
                except Exception:
                    out_sd_raw = 0.0

                group_results = []
                attribute_results = []
                for idx, x_col in enumerate(functional_avg_cols):
                    # Raw SD for this functional GROUP (average of its attributes)
                    sd_x_raw = 0.0
                    comp_x_cols = []
                    try:
                        pivot_for_std = df_pivot_for_std_target if (df_pivot_for_std_target is not None and not df_pivot_for_std_target.empty) else df_pivoted
                        # Map functional group name to its member attribute columns
                        comp_x_cols = groups_map.get('functional', {}).get(x_col, []) or []
                        if comp_x_cols:
                            x_series = pivot_for_std[comp_x_cols].mean(axis=1, skipna=True)
                            x_vals = x_series.dropna().values
                            if len(x_vals) > 1:
                                sd_x_raw = float(np.std(x_vals, ddof=1))
                    except Exception:
                        sd_x_raw = 0.0

                    beta_std = float(betas_std[idx]) if idx < len(betas_std) else 0.0

                    if sd_x_raw and out_sd_raw:
                        # Correct formula as specified by client: delta_y = beta_std * (change_pct / sd_x_raw) * out_sd_raw
                        # This gives the expected change in Y (in original units) for a change_pct change in X
                        delta_y = beta_std * (change_pct / sd_x_raw) * out_sd_raw
                    else:
                        delta_y = 0.0

                    # Display name is the functional group name (average column)
                    attr_name = str(x_col)

                    # Extract attribute names for this functional group
                    attribute_names = []
                    try:
                        for col_name in comp_x_cols or []:
                            if isinstance(col_name, str) and ':' in col_name:
                                _, n = col_name.split(':', 1)
                                attribute_names.append(n.strip())
                            else:
                                attribute_names.append(str(col_name))
                    except Exception:
                        attribute_names = []

                    group_results.append({
                        'functional_group': attr_name,
                        'beta_standardized': round(float(beta_std), 4),
                        'sd_x': round(float(sd_x_raw), 4),
                        'sd_y': round(float(out_sd_raw), 4),
                        'delta_y': round(float(delta_y), 4),
                        'attributes': attribute_names
                    })

                # --- Per-attribute effects (individual functional attributes -> spend) ---
                try:
                    cols_required_attr = list(functional_cols) + [y_col]
                    df_xy_attr = df_aug_target[cols_required_attr].dropna()
                except Exception:
                    df_xy_attr = pd.DataFrame()

                if not df_xy_attr.empty and df_xy_attr.shape[0] >= 3:
                    try:
                        X_attr = df_xy_attr[functional_cols].values
                        # Reuse y_vec (same y_col)
                        y_vec_attr = df_xy_attr[y_col].values

                        # Ensure data types are consistent before calculations
                        X_attr = X_attr.astype(np.float64)
                        y_vec_attr = y_vec_attr.astype(np.float64)

                        # Standardize X and y (ddof=1)
                        x_means_attr = np.mean(X_attr, axis=0)
                        x_stds_attr = np.std(X_attr, axis=0, ddof=1)
                        x_stds_attr_safe = np.where(x_stds_attr == 0, 1.0, x_stds_attr)
                        X_attr_std = (X_attr - x_means_attr) / x_stds_attr_safe

                        y_mean_attr = float(np.mean(y_vec_attr))
                        y_std_attr = float(np.std(y_vec_attr, ddof=1))
                        y_std_attr_safe = y_std_attr if y_std_attr != 0 else 1.0
                        y_attr_std = (y_vec_attr - y_mean_attr) / y_std_attr_safe

                        model_attr_std = LinearRegression().fit(X_attr_std, y_attr_std)
                        betas_attr_std = model_attr_std.coef_
                    except Exception:
                        betas_attr_std = np.zeros(len(functional_cols))

                    for a_idx, a_col in enumerate(functional_cols):
                        # Raw SD for individual attribute
                        sd_ax_raw = 0.0
                        try:
                            pivot_for_std = df_pivot_for_std_target if (df_pivot_for_std_target is not None and not df_pivot_for_std_target.empty) else df_pivoted
                            if a_col in pivot_for_std.columns:
                                a_vals = pivot_for_std[a_col].dropna().values
                                if len(a_vals) > 1:
                                    sd_ax_raw = float(np.std(a_vals, ddof=1))
                        except Exception:
                            sd_ax_raw = 0.0

                        beta_attr_std = float(betas_attr_std[a_idx]) if a_idx < len(betas_attr_std) else 0.0

                        if sd_ax_raw and out_sd_raw:
                            # Correct formula as specified by client: delta_y_attr = beta_attr_std * (change_pct / sd_ax_raw) * out_sd_raw
                            # This gives the expected change in Y (in original units) for a change_pct change in X
                            delta_y_attr = beta_attr_std * (change_pct / sd_ax_raw) * out_sd_raw
                        else:
                            delta_y_attr = 0.0

                        # Pretty attribute name
                        if isinstance(a_col, str) and ':' in a_col:
                            _, a_name = a_col.split(':', 1)
                            a_name = a_name.strip()
                        else:
                            a_name = str(a_col)

                        attribute_results.append({
                            'attr_name': a_name,
                            'beta_standardized': round(float(beta_attr_std), 4),
                            'sd_x': round(float(sd_ax_raw), 4),
                            'sd_y': round(float(out_sd_raw), 4),
                            'delta_y': round(float(delta_y_attr), 4)
                        })

                v2_groups.append({
                    'outcome_group': y_col,
                    'change_pct': change_pct,
                    'results': group_results,
                    'attribute_results': attribute_results
                })

            return {
                'version': 'V2',
                'description': description,
                'change_pct': change_pct,
                'groups': v2_groups
            }

        regression_v2 = None
        regression_v2_inverted = None
        try:
            regression_v2 = _compute_regression_v2(
                df_aug_target=df_aug,
                df_pivot_for_std_target=df_raw_pivoted if (df_raw_pivoted is not None and not df_raw_pivoted.empty) else df_pivoted,
                description='Functional group averages -> Spend (standardized), with configurable change impact'
            )
            if spend_cols:
                df_pivoted_inverted = _invert_spend_columns(df_pivoted, spend_cols)
                df_raw_pivoted_inverted = _invert_spend_columns(df_raw_pivoted, spend_cols)
                df_aug_inverted = _build_augmented_df(df_pivoted_inverted, groups_map)
                regression_v2_inverted = _compute_regression_v2(
                    df_aug_target=df_aug_inverted,
                    df_pivot_for_std_target=df_raw_pivoted_inverted if (df_raw_pivoted_inverted is not None and not df_raw_pivoted_inverted.empty) else df_pivoted_inverted,
                    description='Functional group averages -> Inverted Spend (standardized), with configurable change impact'
                )
        except Exception:
            regression_v2 = None
            regression_v2_inverted = None

        

        return {
            'status': 'success',
            'survey_id': survey_ids_list,  # Using survey_ids as project_id equivalent
            'regressions': base_group_results,
            'grouped_regressions': grouped_results,
            'raw_score_std_dev': raw_score_std_dev,
            'zscore': use_zscore,
            'invert_spend': invert_spend,
            'regressionV2': regression_v2,
            'regressionV2Inverted': regression_v2_inverted,
            'regressionV2Active': regression_v2_inverted if invert_spend else regression_v2
        }

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        # Provide more specific error messages based on error type
        if "database" in str(e).lower() or "connection" in str(e).lower():
            raise HTTPException(status_code=503, detail="Database connection error. Please try again later.")
        elif "memory" in str(e).lower() or "out of memory" in str(e).lower():
            raise HTTPException(status_code=507, detail="Insufficient memory to process the request. Please reduce the data size.")
        elif "timeout" in str(e).lower():
            raise HTTPException(status_code=504, detail="Request timeout. The operation took too long to complete.")
        else:
            raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@app.get("/healthcheck")
async def healthcheck():
    # Return a simple status message with HTTP 200
    return {"status": "healthy"}

@app.get("/test_mongodb_simple")
async def test_mongodb_simple():
    """Simple test endpoint to check MongoDB connection"""
    try:
        print("DEBUG: Testing MongoDB connection...")
        
        # Test basic connection
        from app.db.mongo import get_mongo_db
        mongo_db = get_mongo_db()
        print(f"DEBUG: MongoDB connection successful, database: {mongo_db.name}")
        
        # Test AdvancedRawDataRecord
        test_collection = AdvancedRawDataRecord.get_collection()
        print(f"DEBUG: Collection name: {test_collection.name}")
        
        # Test a simple count
        count = test_collection.count_documents({})
        print(f"DEBUG: Collection has {count} documents")
        
        return {
            "status": "success",
            "database_name": mongo_db.name,
            "collection_name": test_collection.name,
            "total_documents": count
        }
        
    except Exception as e:
        print(f"DEBUG: MongoDB test failed: {e}")
        import traceback
        print(f"DEBUG: Traceback: {traceback.format_exc()}")
        return {
            "status": "error",
            "error": str(e),
            "error_type": str(type(e))
        }


@app.get("/debug_database_structure")
async def debug_database_structure_endpoint(request: Request, db: Session = Depends(get_db)):
    """
    Debug endpoint to understand the structure of database records.
    This helps identify what fields are actually available for data retrieval.
    """
    try:
        # Get survey IDs from query params or try to find some
        survey_ids_param = request.query_params.get("survey_ids")
        
        if survey_ids_param:
            if isinstance(survey_ids_param, str):
                survey_ids = [int(sid) for sid in survey_ids_param.split(",") if sid.strip()]
            else:
                survey_ids = [int(survey_ids_param)]
        else:
            # Try to find some survey IDs
            try:
                all_docs = AdvancedRawDataRecord.find({}, {"survey_id": 1})
                found_ids = set()
                for d in all_docs:
                    sid = d.get("survey_id")
                    if sid is not None:
                        try:
                            found_ids.add(int(sid))
                        except Exception:
                            continue
                survey_ids = sorted(list(found_ids))[:3]  # Take first 3
            except Exception:
                survey_ids = []
        
        if not survey_ids:
            return {"error": "No survey IDs found or provided"}
        
        # Use the debug function from helpers
        debug_info = debug_database_structure(survey_ids, limit=3)
        
        return {
            "status": "success",
            "survey_ids_checked": survey_ids,
            "debug_info": debug_info
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"error": str(e)}

@app.get("/ping")
@limiter.limit("5/minute")
async def ping(request: Request, db: Session = Depends(get_db)):
    try:
        db.execute(text('SELECT 1'))
        return '\n\n----------- Connection successful!-----------'
    except Exception as e:
        return '\n\n----------- Connection failed ! ERROR: ' + str(e)

@app.get("/survey_workspace/{survey_workspace_id}")
async def survey_workspace(survey_workspace_id: int, request: Request, db: Session = Depends(get_db)):
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        logger.info(f"Starting survey_workspace processing for ID: {survey_workspace_id}")
        
        survey_workspace = db.get(SurveyWorkspace, survey_workspace_id)
        if not survey_workspace:
            logger.error(f"Survey workspace not found for ID: {survey_workspace_id}")
            raise HTTPException(status_code=404, detail="Survey workspace not found")
        
        logger.info(f"Found survey workspace: {survey_workspace.id}")
        
        new_result = survey_workspace.result.copy()
        logger.info(f"Survey workspace result type: {type(new_result)}, content: {new_result}")
        
        if not new_result:
            logger.error("Survey workspace result is None or empty")
            raise HTTPException(status_code=400, detail="Survey workspace has no result data")
        
        export_id = new_result.get('export_id')
        logger.info(f"Export ID: {export_id}")
        
        generated_files = new_result.get('generated_files', [])
        logger.info(f"Generated files type: {type(generated_files)}, content: {generated_files}")
        
        value_labels = survey_workspace.workspace_metadata.get('variable_value_labels', {})
        logger.info(f"Value labels type: {type(value_labels)}, length: {len(value_labels) if isinstance(value_labels, (dict, list, str)) else 'unknown'}")
        
        # Parse generated_files if it's a JSON string
        if isinstance(generated_files, str):
            try:
                generated_files = json.loads(generated_files)
                logger.info(f"Parsed generated_files from JSON string: {generated_files}")
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse generated_files JSON: {e}")
                generated_files = []

        if isinstance(value_labels, str):
            try:
                value_labels = json.loads(value_labels)
                logger.info(f"Parsed value_labels from JSON string: {len(value_labels)} items")
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse value_labels JSON: {e}")
                value_labels = {}
        
        # Pass raw value_labels to Celery - transformation will happen there
        if not generated_files:
            logger.error("No generated files found")
            raise HTTPException(status_code=400, detail="No generated files found")
        
        logger.info(f"Processing {len(generated_files)} generated files")

        new_result['spss_files'] = []
        survey_workspace.result = new_result
        db.commit()

        logger.info(f"Survey workspace result type: {type(survey_workspace.result)}, content: {survey_workspace.result}")

        # db.commit()
        
        # for i, file in enumerate(generated_files):
        #     logger.info(f"Processing file {i+1}/{len(generated_files)}: {file}")
            
        #     try:
        #         if isinstance(file, str):
        #             _files = json.loads(file)
        #         else:
        #             _files = file
        #         logger.info(f"Parsed file data: {_files}")
        #     except json.JSONDecodeError as e:
        #         logger.error(f"Failed to parse file JSON: {e}")
        #         continue
            
        #     if 'file_path' not in _files:
        #         logger.error(f"No file_path in parsed file data: {_files}")
        #         continue
                
        #     file_path = _files['file_path']
        #     file_path = file_path[1:] if file_path.startswith("/") else file_path
        #     logger.info(f"Processing file path: {file_path}")
            
        #     if not export_id:
        #         logger.error("Export ID is None or empty")
        #         raise HTTPException(status_code=400, detail="Export ID is missing")
            
        #     # task = convert_csv_to_spss.delay(_files['file_path'], value_labels, export_id)
        #     # return {"task_id": task.id, "status": "queued"}
            
        #     output_filename = file_path.split('/')[-1]
        #     # Replace .csv extension with .sav for SPSS format
        #     if output_filename.lower().endswith('.csv'):
        #         output_filename = output_filename[:-4] + '.sav'
        #     elif not output_filename.lower().endswith('.sav'):
        #         output_filename = output_filename + '.sav'
        #     output_path = f'app/storage/app/exports/{export_id}/{output_filename}'
        #     logger.info(f"Output path: {output_path}")
            
        #     # Ensure output directory exists
        #     output_dir = os.path.dirname(output_path)
        #     os.makedirs(output_dir, exist_ok=True)
        #     logger.info(f"Created output directory: {output_dir}")

        #     # 1. Read CSV
        #     logger.info(f"Reading CSV file: {file_path}")
        #     if not os.path.exists(file_path):
        #         logger.error(f"CSV file does not exist: {file_path}")
        #         raise HTTPException(status_code=404, detail=f"CSV file not found: {file_path}")
                
        #     df = pd.read_csv(file_path)
        #     logger.info(f"CSV loaded successfully. Shape: {df.shape}")
            
        #     # Sanitize column names for SPSS compatibility
        #     original_columns = df.columns.tolist()
        #     df.columns = [sanitize_spss_name(col) for col in df.columns]
        #     sanitized_columns = df.columns.tolist()
            
        #     # Log any columns that were changed
        #     for orig, sanitized in zip(original_columns, sanitized_columns):
        #         if orig != sanitized:
        #             logger.warning(f"Sanitized column name: '{orig}' -> '{sanitized}'")

        #     # 3. Save to SPSS
        #     logger.info(f"Saving to SPSS format: {output_path}")
        #     pyreadstat.write_sav(
        #         df,
        #         output_path,
        #         variable_value_labels=value_labels
        #     )
        #     logger.info("SPSS file saved successfully")
            
        #     return {"status": "done", "output": output_path}

        task = convert_csv_to_spss.delay(generated_files, value_labels, survey_workspace_id)
        return {"task_id": task.id, "status": "queued"}
            
        logger.error("No files were successfully processed")
        raise HTTPException(status_code=400, detail="No files could be processed")
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in survey_workspace: {str(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
    

@app.post('/generate_excel_charts_xlsxwriter')
@limiter.limit("100/minute")
async def generate_excel_charts_xlsxwriter(request: Request, chart_request: ExcelChartsRequest, db: Session = Depends(get_db)):
    """Generate Excel file with native charts using xlsxwriter library"""
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        # Get workspace from database
        workspace = db.query(SurveyWorkspace).filter(SurveyWorkspace.id == chart_request.workspace_id).first()
        
        if not workspace:
            raise HTTPException(status_code=404, detail="Workspace not found")
            
        if not workspace.result:
            raise HTTPException(status_code=400, detail="No chart data found in workspace")

        # Parse charts from workspace result
        charts_data = workspace.result
        if not charts_data:
            raise HTTPException(status_code=400, detail="No charts to process")

        # Include metadata (contains settings like font family and text color)
        # Ensure charts_data is a mutable dict
        if not isinstance(charts_data, dict):
            charts_data = dict(charts_data) if charts_data else {}

        if workspace.workspace_metadata:
            # workspace_metadata is already a dict (JSON column)
            charts_data['metadata'] = workspace.workspace_metadata

        logger.info(f"Generating Excel with xlsxwriter for workspace: {workspace.name} (ID: {workspace.id})")

        # Create Excel file with charts using xlsxwriter
        excel_file_path = create_excel_with_charts_xlsxwriter(charts_data, workspace.name)
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'charts_xlsxwriter_{workspace.name}_{timestamp}.xlsx'
        
        # Read file content
        with open(excel_file_path, 'rb') as f:
            file_content = f.read()
        
        # Clean up temporary file
        os.unlink(excel_file_path)
        
        # Return as streaming response
        return StreamingResponse(
            io.BytesIO(file_content),
            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"'
            }
        )
        
    except Exception as e:
        logger.error(f'Excel chart generation error (xlsxwriter): {str(e)}')
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate Excel file with xlsxwriter: {str(e)}"
        )

@app.post('/generate_pdf_charts')
@limiter.limit("100/minute")
async def generate_pdf_charts(request: Request, chart_request: ExcelChartsRequest, db: Session = Depends(get_db)):
    """Generate PDF file with beautiful charts from survey workspace data"""
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        # Get workspace from database
        workspace = db.query(SurveyWorkspace).filter(SurveyWorkspace.id == chart_request.workspace_id).first()
        
        if not workspace:
            raise HTTPException(status_code=404, detail="Workspace not found")
            
        if not workspace.result:
            raise HTTPException(status_code=400, detail="No chart data found in workspace")

        # Parse charts from workspace result
        charts_data = workspace.result
        if not charts_data:
            raise HTTPException(status_code=400, detail="No charts to process")

        # Include metadata (contains settings like font family and text color)
        # Ensure charts_data is a mutable dict
        if not isinstance(charts_data, dict):
            charts_data = dict(charts_data) if charts_data else {}

        if workspace.workspace_metadata:
            # workspace_metadata is already a dict (JSON column)
            charts_data['metadata'] = workspace.workspace_metadata

        logger.info(f"Generating PDF with charts for workspace: {workspace.name} (ID: {workspace.id})")

        # Create PDF file with charts
        pdf_file_path = create_pdf_with_charts(charts_data, workspace.name)
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'charts_report_{workspace.name}_{timestamp}.pdf'
        
        # Read file content
        with open(pdf_file_path, 'rb') as f:
            file_content = f.read()
        
        # Clean up temporary file
        os.unlink(pdf_file_path)
        
        # Return as streaming response
        return StreamingResponse(
            io.BytesIO(file_content),
            media_type='application/pdf',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"'
            }
        )
        
    except Exception as e:
        logger.error(f'PDF chart generation error: {str(e)}')
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate PDF file: {str(e)}"
        )


@app.post('/generate_powerpoint_charts')
@limiter.limit("100/minute")
async def generate_powerpoint_charts(request: Request, chart_request: ExcelChartsRequest, db: Session = Depends(get_db)):
    """Generate PowerPoint file with professional charts from survey workspace data"""
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        # Get workspace from database
        workspace = db.query(SurveyWorkspace).filter(SurveyWorkspace.id == chart_request.workspace_id).first()
        
        if not workspace:
            raise HTTPException(status_code=404, detail="Workspace not found")
            
        if not workspace.result:
            raise HTTPException(status_code=400, detail="No chart data found in workspace")

        # Parse charts from workspace result
        charts_data = workspace.result
        if not charts_data:
            raise HTTPException(status_code=400, detail="No charts to process")

        # Include metadata (contains settings like font family and text color)
        # Ensure charts_data is a mutable dict
        if not isinstance(charts_data, dict):
            charts_data = dict(charts_data) if charts_data else {}

        if workspace.workspace_metadata:
            # workspace_metadata is already a dict (JSON column)
            charts_data['metadata'] = workspace.workspace_metadata

        logger.info(f"Generating PowerPoint with charts for workspace: {workspace.name} (ID: {workspace.id})")

        # Create PowerPoint file with charts
        pptx_file_path = create_powerpoint_with_charts(charts_data, workspace.name)
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'charts_presentation_{workspace.name}_{timestamp}.pptx'
        
        # Read file content
        with open(pptx_file_path, 'rb') as f:
            file_content = f.read()
        
        # Clean up temporary file
        os.unlink(pptx_file_path)
        
        # Return as streaming response
        return StreamingResponse(
            io.BytesIO(file_content),
            media_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"'
            }
        )
        
    except Exception as e:
        logger.error(f'PowerPoint chart generation error: {str(e)}')
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate PowerPoint file: {str(e)}"
        )


@app.get('/compute_brand_scores/{survey_id}')
async def compute_brand_scores(survey_id: int, request: Request, db: Session = Depends(get_db), db_act: Session = Depends(get_act_db)):
    """
    Compute brand scores for a given survey.

    Purpose:
    - Builds a mapping of BRC (brand response code) to brand names from the ACT SQL database
      (via `act.variables.config`), keyed by projects that match the survey's code.
    - Scans `AdvancedRawDataRecord` for the specified `survey_id` and aggregates per-brand
      attribute scores using the minmax_rt value from each variable's raw data
      structure: [score, brc, minmax_rt, value].
    - Persists the computed brand scores to Mongo (`brand_scores` collection) via `BrandScoreRecord`.

    Path params:
    - survey_id: int. Identifier of the survey whose brand scores should be computed.
    
    Query params:
    - attribute_types: JSON string (optional). Mapping of variable names to their attribute types.
      Format: {"variable_name": "emotional", "another_var": "functional"}
      Alternative: individual parameters like ?var1=emotional&var2=functional

    Behavior:
    1) Look up the survey in SQL to obtain its `code`.
    2) Find ACT projects matching that code and merge their brand mappings.
    3) Read all `AdvancedRawDataRecord` documents for `survey_id` and, for each variable,
       extract `minmax_rt` (index 2) and aggregate it per brand (BRC).
    4) Shape the output as a list of brands, each with a list of attribute objects
       including the variable name and minmax_rt score.
    5) Upsert the resulting structure into `brand_scores` for this survey.

    Returns (JSON):
    - status: "success" on success
    - brand_scores: List[{ brc, name, attributes: [{ variable, category, selection_mode, score }] }]
    - brand_maps: Dict of ACT project id -> BRC->brand mapping used (if available)

    Notes:
    - If the ACT database is not configured, the function falls back to building the mapping using
      `build_brand_mapping(survey_id)`.
    - The attribute `selection_mode` is determined from the provided attribute_types mapping.
      If no mapping is provided or a variable is not found in the mapping, it defaults to 'functional'.
    - Errors are returned as HTTP 404/500 with explanatory details.
    """
    try:
        # 1) Resolve folder/workspace and brand mapping from ACT SQL tables
        project = AdvancedRawDataRecord.find_one({"survey_id": survey_id})
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Get survey codes from the SQL database using the survey_id
        survey = db.query(Survey).filter(Survey.id == survey_id).first()
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found in SQL database")
        
        survey_codes = [survey.code] if survey.code else []
        
        # Parse attribute_type mapping from query parameters
        # Expected format: ?attribute_types={"variable_name": "emotional", "another_var": "functional"}
        attribute_types = {}
        attribute_types_param = request.query_params.get("attribute_types")
        if attribute_types_param:
            try:
                import json
                attribute_types = json.loads(attribute_types_param)
            except json.JSONDecodeError:
                # If JSON parsing fails, try to parse as individual parameters
                # Format: ?var1=emotional&var2=functional
                for key, value in request.query_params.items():
                    if key != "attribute_types":
                        attribute_types[key] = value
        # Find ACT projects that match the survey codes using ACT database
        if db_act is None:
            # ACT database not configured, skip ACT project lookup
            act_projects = []
            act_project_ids = []
            act_project_codes = []
        else:
            
            act_projects = (db_act.query(ActProject)
                            .filter(ActProject.code.in_(survey_codes))
                            .all()) if survey_codes else []
                
            # Get both ACT project IDs and codes
            act_project_ids = [act_project.id for act_project in act_projects]
            act_project_codes = [act_project.code for act_project in act_projects]
        
        # Build brand mappings for all matching ACT projects
        brand_maps = {}
        for act_project_id in act_project_ids:
            brand_maps[act_project_id] = build_brand_mapping(act_project_id)
        
        # Use all brand mappings, or fall back to project_id if no matches
        if act_project_ids:
            # Merge all brand mappings into one comprehensive map
            all_brand_map = {}
            for act_project_id, brand_map in brand_maps.items():
                all_brand_map.update(brand_map)
            brand_map = all_brand_map
        else:
            # Fallback to original project_id if no ACT projects found
            brand_map = build_brand_mapping(survey_id)

        # 2) Aggregate ACT raw RTs per brand code (brc) from Mongo AdvancedRawDataRecord
        docs = list(AdvancedRawDataRecord.find({"survey_id": survey_id}))
        if not docs:
            raise HTTPException(status_code=404, detail="No raw score records found")

        # Build attribute scores per BRC
        brc_attr_values = {}
        
        for doc in docs:
            pid = doc.get("participant_id")
            raw_scores = doc.get("raw_scores", {})
            
            if not raw_scores:
                continue
                
            # Process each variable's data
            for var_name, value_data in raw_scores.items():
                if not isinstance(value_data, list) or len(value_data) < 3:
                    continue
                    
                # Extract score, brc, and minmax_rt from the array
                score = value_data[0] if len(value_data) > 0 else None
                brc_val = value_data[1] if len(value_data) > 1 else None
                minmax_rt = value_data[2] if len(value_data) > 2 else None
                
                # Skip if no BRC value
                if brc_val is None:
                    continue
                    
                brc_key = str(brc_val)
                if brc_key not in brc_attr_values:
                    brc_attr_values[brc_key] = {}
                
                # Store the minmax_rt score for this variable and BRC
                if minmax_rt is not None:
                    brc_attr_values[brc_key].setdefault(var_name, []).append(minmax_rt)

        # 2b) Fallback: Also scan AnalysisRecord to capture additional (variable, brc) pairs
        # that may have been overwritten when flattening into advanced_raw_data
        try:
            analysis_docs = list(AnalysisRecord.find({"survey_id": survey_id}, {"data": 1}))
            for doc in analysis_docs:
                for block in doc.get("data", []) or []:
                    block_brc = block.get("brc")
                    responses = block.get("responses", []) or []
                    for resp in responses:
                        var_name = resp.get("variable")
                        if not var_name:
                            continue
                        resp_brc = resp.get("brc", block_brc)
                        if resp_brc is None:
                            continue
                        minmax_rt = resp.get("minmax_rt")
                        if minmax_rt is None:
                            continue
                        brc_key = str(resp_brc)
                        if brc_key not in brc_attr_values:
                            brc_attr_values[brc_key] = {}
                        brc_attr_values[brc_key].setdefault(var_name, []).append(minmax_rt)
        except Exception:
            # Fallback is best-effort; ignore errors to not impact primary flow
            pass

        # 3) Build brand scores from the minmax_rt data
        brand_scores = []
        for brc_key, attr_dict in brc_attr_values.items():
            brand_name = brand_map.get(brc_key, None)
            attributes = []
            
            for var_name, minmax_rt_list in attr_dict.items():
                if not minmax_rt_list:
                    continue
                    
                # Use the first minmax_rt value (or average if multiple participants have the same BRC)
                minmax_rt_score = minmax_rt_list[0] if minmax_rt_list else 0
                
                # Derive attribute type from dynamic mapping or fallback to functional
                def _selection_mode(name, attribute_types_map):
                    # First try to find exact match in the provided attribute_types
                    if name in attribute_types_map:
                        return attribute_types_map[name]
                    
                    # Try to find match by cleaning the name (remove prefix if exists)
                    parts = name.split(":")
                    clean = parts[-1].strip().lower() if len(parts) > 1 else name.strip().lower()
                    
                    # Look for the cleaned name in the mapping
                    for var_name, attr_type in attribute_types_map.items():
                        var_parts = var_name.split(":")
                        var_clean = var_parts[-1].strip().lower() if len(var_parts) > 1 else var_name.strip().lower()
                        if clean == var_clean:
                            return attr_type
                    
                    # If no mapping found, default to functional
                    return 'functional'

                attributes.append({
                    "variable": var_name,
                    "category": "brand_equity",
                    "selection_mode": _selection_mode(var_name, attribute_types),
                    "score": minmax_rt_score  # Use minmax_rt score
                })
            
            # Add the brand with its attributes to brand_scores
            brand_scores.append({
                "brc": brc_key,
                "name": brand_name or f"BRC {brc_key}",
                "attributes": attributes
            })

        # 4) Save into Mongo brand_scores
        out_doc = {
            "survey_id": survey_id,
            "brand_scores": brand_scores
        }

        # Upsert by survey_id
        BrandScoreRecord.get_collection().delete_many({"survey_id": survey_id})
        BrandScoreRecord.insert(out_doc)

        return {"status": "success", "brand_scores": brand_scores, "brand_maps": brand_maps}

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get('/brand_scores')
async def get_brand_scores(survey_id: int):
    """
    Fetch brand scores for a given survey ID from MongoDB
    """
    try:
        # Query the BrandScoreRecord collection for the given project
        brand_score_record = BrandScoreRecord.find_one({"survey_id": survey_id})
        
        if not brand_score_record:
            raise HTTPException(status_code=404, detail="Brand scores not found for this project")
        
        # Return the brand scores data
        return {
            "status": "success",
            "survey_id": survey_id,
            "data": brand_score_record
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get('/brc_mapping/{project_id}')
async def get_brc_mapping(project_id: int):
    """
    Get the BRC mapping configuration for a specific ACT project ID.
    This shows the act.variables.config structure that maps BRC values to brand names.
    """
    try:
       
        
        if SessionLocalAct is None:
            return {
                "status": "error",
                "project_id": project_id,
                "message": "ACT database not configured",
                "variables": [],
                "brc_mapping": {}
            }
        
        db_session = SessionLocalAct()
        try:
            # Get all variables for the project
            variables = (db_session.query(ActVariable)
                       .filter(ActVariable.project_id == project_id)
                       .all())
            
            if not variables:
                return {
                    "status": "success",
                    "project_id": project_id,
                    "message": "No variables found for this project",
                    "variables": [],
                    "brc_mapping": {}
                }
            
            # Extract BRC mapping from variables config
            brc_mapping = {}
            variables_data = []
            
            for var in variables:
                var_data = {
                    "id": var.id,
                    "name": var.name,
                    "config": var.config,
                    "created_at": var.created_at.isoformat() if var.created_at else None,
                    "updated_at": var.updated_at.isoformat() if var.updated_at else None
                }
                variables_data.append(var_data)
                
                # Extract BRC mapping if config exists
                if var.config and isinstance(var.config, dict):
                    criteria = var.config.get('criteria', [])
                    for item in criteria:
                        try:
                            conds = item.get('conditions', []) or []
                            brc_cond = next((c for c in conds if str(c.get('var')).lower() == 'brc'), None)
                            if brc_cond:
                                brc_val = str(brc_cond.get('val')) if brc_cond.get('val') is not None else None
                                if brc_val:
                                    brand_name = item.get('equivalent') or item.get('label') or item.get('value')
                                    if brand_name:
                                        brc_mapping[str(brc_val)] = str(brand_name)
                        except Exception as e:
                            continue
            
            return {
                "status": "success",
                "project_id": project_id,
                "variables_count": len(variables),
                "variables": variables_data,
                "brc_mapping": brc_mapping,
                "message": f"Found {len(variables)} variables, {len(brc_mapping)} BRC mappings"
            }
            
        finally:
            db_session.close()
            
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post('/background_remover')
@limiter.limit("50 per minute")
async def background_remover(request: Request, file: UploadFile = File(...)):
    """
    Accepts an uploaded image file and returns a processed image (background removed).

    Frontend (Vue/TS) sends:
        FormData -> { file: <blob> }  as multipart/form-data
        POST `${baseURL}/background_remover`
        responseType: "blob"
        headers: { 'Authorization': `Bearer ${token}` }
    """
    try:
        # Verify authentication token
        token = request.headers.get('Authorization')
        if not verify_sanctum_token(token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        
        # Ensure a file was sent
        if not file.filename:
            raise HTTPException(status_code=400, detail="No file selected")

        # Read the uploaded image
        contents = await file.read()
        input_image = Image.open(io.BytesIO(contents))
        
        # Remove background using rembg
        output_image = remove(input_image)
        
        # Save the processed image to a BytesIO buffer
        img_io = io.BytesIO()
        output_image.save(img_io, format='PNG')
        img_io.seek(0)

        return Response(
            content=img_io.getvalue(),
            media_type='image/png',
            headers={
                'Content-Disposition': 'inline; filename="background_removed.png"'
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f'Background remover error: {str(e)}')
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to process image: {str(e)}")


@app.post('/image_enhancer')
@limiter.limit("50 per minute")
async def image_enhancer(
    request: Request,
    file: UploadFile = File(...),
    brightness: float = Form(1.0),
    contrast: float = Form(1.0),
    sharpness: float = Form(1.0),
    color: float = Form(1.0)
):
    """
    Accepts an uploaded image file and returns an enhanced image.

    Frontend (Vue/TS) sends:
        FormData -> { file: <blob>, brightness?: number, contrast?: number, sharpness?: number, color?: number }
        POST `${baseURL}/image-enhancer`
        responseType: "blob"
        headers: { 'Authorization': `Bearer ${token}` }
    
    Enhancement parameters (optional, default to 1.0):
        - brightness: 0.0 (black) to 2.0+ (brighter), default 1.0
        - contrast: 0.0 (gray) to 2.0+ (more contrast), default 1.0
        - sharpness: 0.0 (no extra sharpening) to 2.0+ (stronger de‑blur), default 1.0
        - color: 0.0 (B&W) to 2.0+ (more saturated), default 1.0
    """
    try:
        # Verify authentication token
        token = request.headers.get('Authorization')
        if not verify_sanctum_token(token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        
        # Ensure a file was sent
        if not file.filename:
            raise HTTPException(status_code=400, detail="No file selected")

        # Read the uploaded image
        contents = await file.read()
        original_image = Image.open(io.BytesIO(contents))

        # Preserve transparency if present by separating alpha channel
        has_alpha = original_image.mode in ("RGBA", "LA") or ("transparency" in original_image.info)
        alpha_channel = None
        if has_alpha:
            if original_image.mode not in ("RGBA", "LA"):
                original_image = original_image.convert("RGBA")
            alpha_channel = original_image.split()[-1]  # A channel
            base_rgb = original_image.convert("RGB")
        else:
            base_rgb = original_image.convert("RGB")

        input_image = base_rgb
        
        # Apply global enhancements
        enhancer = ImageEnhance.Brightness(input_image)
        enhanced = enhancer.enhance(brightness)
        
        enhancer = ImageEnhance.Contrast(enhanced)
        enhanced = enhancer.enhance(contrast)
        
        enhancer = ImageEnhance.Color(enhanced)
        color_adjusted = enhancer.enhance(color)

        # NATURAL 2× ENHANCEMENT PIPELINE (Soft denoise + soft sharpen + 2× upscale)
        # Convert PIL image -> NumPy (RGB -> BGR for OpenCV)
        img_np = np.array(color_adjusted)
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)

        # 1. Gentle denoise
        denoised = cv2.fastNlMeansDenoisingColored(
            img_bgr, None,
            DENOISE_STRENGTH, DENOISE_STRENGTH,
            7, 21
        )

        # 2. Soft unsharp mask
        blur = cv2.GaussianBlur(
            denoised,
            (0, 0),
            sigmaX=USM_RADIUS_SIGMA,
            sigmaY=USM_RADIUS_SIGMA
        )

        usm = cv2.addWeighted(denoised, 1 + USM_AMOUNT, blur, -USM_AMOUNT, 0)
        natural = cv2.addWeighted(denoised, BLEND_ORIGIN, usm, BLEND_SHARP, 0)

        # 3. 2× upscale with bicubic interpolation
        h, w = natural.shape[:2]
        upscaled = cv2.resize(
            natural,
            (int(w * SCALE_FACTOR), int(h * SCALE_FACTOR)),
            interpolation=cv2.INTER_CUBIC
        )

        # Back to PIL (RGB) for saving
        upscaled_rgb = cv2.cvtColor(upscaled, cv2.COLOR_BGR2RGB)
        output_image = Image.fromarray(upscaled_rgb)

        # Re-attach (scaled) alpha channel if original image had transparency
        if alpha_channel is not None:
            alpha_resized = alpha_channel.resize(output_image.size, resample=Image.LANCZOS)
            output_image = output_image.convert("RGBA")
            output_image.putalpha(alpha_resized)
        
        # Save the processed image to a BytesIO buffer
        img_io = io.BytesIO()
        output_image.save(img_io, format='PNG')
        img_io.seek(0)

        return Response(
            content=img_io.getvalue(),
            media_type='image/png',
            headers={
                'Content-Disposition': 'inline; filename="enhanced.png"'
            }
        )

    except ValueError as e:
        logger.error(f'Image enhancer parameter error: {str(e)}')
        raise HTTPException(status_code=400, detail=f"Invalid parameter value: {str(e)}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f'Image enhancer error: {str(e)}')
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Failed to enhance image: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get('PORT', 5001))
    uvicorn.run("main_fastapi:app", host="0.0.0.0", port=port, reload=True)
