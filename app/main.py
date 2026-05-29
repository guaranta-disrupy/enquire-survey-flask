from flask import Flask, session, Response, request, jsonify, abort, make_response, send_file  # type: ignore
from flask_cors import CORS  # type: ignore
from sqlalchemy.sql import text  # type: ignore
from datetime import datetime, timezone
from flask_limiter import Limiter  # type: ignore
from flask_limiter.util import get_remote_address  # type: ignore
from flask_sqlalchemy import SQLAlchemy  # type: ignore
from sqlalchemy.ext.hybrid import hybrid_property  # type: ignore
from sqlalchemy.sql import func  # type: ignore
from sqlalchemy import select  # type: ignore

import os
import csv
import tempfile
import shutil
from flask import send_file, jsonify
from werkzeug.utils import secure_filename
import os
import io
import zipfile
from flask import request, send_file, current_app
import matplotlib.pyplot as plt
import matplotlib.patheffects as PathEffects
import numpy as np
from matplotlib.colors import to_rgb

from sklearn.metrics import silhouette_score, silhouette_samples
from sklearn.cluster import KMeans

from scipy.stats import zscore
import numpy as np
from collections import Counter, defaultdict
import matplotlib.pyplot as plt
import seaborn as sns
import base64
import io
from PIL import Image, ImageEnhance
from rembg import remove

from flask_caching import Cache  # type: ignore
from flask_pymongo import PyMongo

from app.db.sql import db, Crosstab, Record, ActRecord, Workspace, Widget, Survey, ClusterWorkspace, User, Team, ClusterSummary, AnalysisProject, AnalysisFolder, AnalysisCluster, PathAnalysis
from app.db.mongo import mongo, AnalysisRecord, ZScoreRecord, RawScoreRecord, DemographicRecord, PathScore

import os
import pandas as pd  # type: ignore
from logging.config import dictConfig
import re
import json
import requests # type: ignore
from functools import wraps
import csv
import base64
import os
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font
from io import BytesIO, StringIO
import pyreadstat  # type: ignore

from app.functions.func import evaluate_formula, convert_datetime, sanctum_protected
from app.helpers import normalize_text, _get_matched_values, build_value_records, _get_matched_scores, get_filtered_items, build_score_matrix, build_value_matrix, build_score_records, _get_all_scores, all_scores, clean_var_name, run_multiple_regression, pivot_scores, compute_mean_scores, group_regression_by_group_name
from itertools import zip_longest
import unicodedata
from app.clustering import get_cluster_data, create_respondent_workbook, compute_demographics_by_cluster, create_cluster_workbook, save_analysis_to_db, parse_analysis_data, run_silhouette_analysis, run_kmeans_clustering, load_clustering_data, validate_clustering_vectors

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
                "filename": f"logs/flask_{today}.log",
                "formatter": "default",
            },
            "console": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": "default",
            },
            # "time-rotate": {
            #     "class": "logging.handlers.TimedRotatingFileHandler",
            #     "filename": "logs/flask.log",
            #     "when": "D",
            #     "interval": 10,
            #     "backupCount": 1,
            #     "formatter": "default",
            #     "atTime": None
            # }
        },
        "root": {"level": "DEBUG", "handlers": ["file"]},
    }
)

app = Flask(__name__)
# CORS(app, supports_credentials=True,
#      resources={r"/*": {"origins": "*", "allow_headers": ["Authorization"]}})

CORS(app, 
     supports_credentials=True,
     resources={r"/*": {
         "origins": "*",
         "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
         "allow_headers": ["Content-Type", "Authorization", "X-Requested-With"],
         "expose_headers": ["Content-Type"]
     }})


limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["500 per minute"],
    storage_uri="memory://"
)


# Get the ALLOWED_IPS from environment variables
# If ALLOWED_IPS is not set, default to an empty string
allowed_ips_str = os.getenv('ALLOWED_IPS', '')

# Convert the comma-separated string into a set of IPs
if allowed_ips_str:
    ALLOWED_IPS = set(allowed_ips_str.split(','))
else:
    ALLOWED_IPS = set()

# engine = create_engine('mysql://'+ os.getenv('MYSQL_USER') +':'+ os.getenv('MYSQL_PASSWORD') +'@'+ os.getenv('MYSQL_HOST') +':'+ os.getenv('MYSQL_PORT') +'/'+ os.getenv('MYSQL_DATABASE'))
# Base.metadata.bind = engine

# Session = sessionmaker(bind=engine)
# session = Session()

# Get MySQL password from Docker secrets
mysql_password_secret_path = '/run/secrets/fluent_db_password'
if os.path.exists(mysql_password_secret_path):
    with open(mysql_password_secret_path, 'r') as secret_file:
        mysql_password = secret_file.read().strip()
else:
    # Fallback to environment variable if secret file doesn't exist
    mysql_password = os.getenv('MYSQL_PASSWORD')

# Use the obtained password in the database URI

app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql://' + os.getenv('MYSQL_USER') + ':' + mysql_password + '@' + os.getenv('MYSQL_HOST') + ':' + os.getenv('MYSQL_PORT') + '/' + os.getenv(
    'MYSQL_DATABASE')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

mongo_password_secret_path = '/run/secrets/fluent_mongodb_password'
if os.path.exists(mongo_password_secret_path):
    with open(mongo_password_secret_path, 'r') as secret_file:
        mongo_password = secret_file.read().strip()
else:
    mongo_password = os.getenv('MONGODB_PASSWORD')

app.config['CACHE_TYPE'] = "SimpleCache"
app.config['CACHE_DEFAULT_TIMEOUT'] = 0
app.config["MONGO_URI"] = (
    f"mongodb://{os.getenv('MONGODB_USERNAME')}:{mongo_password}"
    f"@{os.getenv('MONGODB_URI').replace('mongodb://', '')}/{os.getenv('MONGODB_DATABASE')}?authSource=admin"
)

mongo.init_app(app)

cache = Cache(app)
db.init_app(app)

def check_ip():
    # Allow all if ALLOWED_IPS is empty
    if not ALLOWED_IPS:
        return
    
    client_ip = request.remote_addr
    if client_ip not in ALLOWED_IPS:
        abort(403)  # Forbidden

# Register the middleware
@app.before_request
def before_request_func():
    check_ip()

@app.route('/z_score/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def compute_zscore(project_id):
    try:
        is_reselect = request.args.get('isReselect').lower()

        if is_reselect == "false":
            return jsonify({
                "status": "exists",
                "message": f"Z-score records already exist for project {project_id}",
                "project_id": project_id
            })

        # Fetch matched scores and related analysis folder
        matched_scores, folder_id = _get_matched_scores(project_id, False)
        folder = AnalysisFolder.query.get_or_404(folder_id)

        # Get filtered items for act, fast, and express platforms
        act_items = get_filtered_items(folder, matched_scores, "act")
        fast_items = get_filtered_items(folder, matched_scores, "fast")
        express_items = get_filtered_items(folder, matched_scores, "express")
        fluent_items = get_filtered_items(folder, matched_scores, "fluent_groups")

        # Build score matrices for each platform
        participant_ids, act_array = build_score_matrix(matched_scores, act_items)
        _, fast_array = build_score_matrix(matched_scores, fast_items)
        _, express_array = build_score_matrix(matched_scores, express_items)
        _, fluent_array = build_score_matrix(matched_scores, fluent_items)

        # Compute z-scores for each matrix
        act_zscores = zscore(act_array, axis=0, nan_policy='omit')
        fast_zscores = zscore(fast_array, axis=0, nan_policy='omit')
        express_zscores = zscore(express_array, axis=0, nan_policy='omit')

        # Build z-score records for all platforms
        records = build_score_records(
            project_id, participant_ids,
            act_zscores, act_items,
            fast_zscores, fast_items,
            express_zscores, express_items,
            fluent_array, fluent_items,
            key_name="zscores"
        )

        collection = ZScoreRecord.get_collection()

        # Remove existing records for this project first
        collection.delete_many({"project_id": project_id})

        # Insert records into the collection if available
        if records:
            collection.insert_many(records)

        return jsonify({
            "status": "success",
            "message": f"{len(records)} z-score records inserted for project {project_id}",
            "project_id": project_id
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/variables_scores/<int:workspace_id>', methods=['GET'])
@limiter.limit("500 per minute")
def variables_scores(workspace_id):
    # Fetch folder via SQLAlchemy
    folder = AnalysisFolder.query.filter_by(id=workspace_id).first()
    if not folder:
        return jsonify({'error': 'AnalysisFolder not found'}), 404

    if not folder.variables:
        return jsonify({'error': 'No variables data found in this folder'}), 404

    variables_data = folder.variables
    formatted_vars = []

    # Process Fluent variables
    fluent_vars = variables_data.get('fluent_groups', [])
    for fluent in fluent_vars:
        formatted_vars.append({
            fluent.get('variable'): fluent.get('values')
        })

    # Process Express variables
    express_vars = variables_data.get('express', [])
    for express in express_vars:
        formatted_vars.append({
            express.get('variable'): express.get('values')
        })

    return jsonify(formatted_vars), 200




@app.route('/raw_score/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def raw_score(project_id):
    try:
        is_reselect = request.args.get('isReselect').lower()

        if is_reselect == "false":
            return jsonify({
                "status": "exists",
                "message": f"Raw score records already exist for project {project_id}",
                "project_id": project_id
            })

        matched_scores, folder_id = _get_matched_scores(project_id, False)
        folder = AnalysisFolder.query.get_or_404(folder_id)

        act_items = get_filtered_items(folder, matched_scores, "act")
        fast_items = get_filtered_items(folder, matched_scores, "fast")
        express_items = get_filtered_items(folder, matched_scores, "express")
        fluent_items = get_filtered_items(folder, matched_scores, "fluent_groups")

        participant_ids, act_array = build_score_matrix(matched_scores, act_items)
        _, fast_array = build_score_matrix(matched_scores, fast_items)
        _, express_array = build_score_matrix(matched_scores, express_items)
        _, fluent_array = build_score_matrix(matched_scores, fluent_items)

        records = build_score_records(
            project_id, participant_ids,
            act_array, act_items,
            fast_array, fast_items,
            express_array, express_items,
            fluent_array, fluent_items,
            key_name="raw_scores"
        )

        collection = RawScoreRecord.get_collection()

        # Remove existing records for this project first
        collection.delete_many({"project_id": project_id})

        # Insert new records if any
        if records:
            collection.insert_many(records)

        return jsonify({
            "status": "success",
            "message": f"{len(records)} raw score records inserted for project {project_id}",
            "project_id": project_id,
            "matched_scores": matched_scores,
            "express_items": express_items, 
            "express_array": express_array
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route('/summary_data/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def summary_data(project_id):
    try:
        variable_participant_counts = Counter()
        docs = list(RawScoreRecord.find({"project_id": project_id}))

        if not docs:
            return jsonify({"status": "error", "message": "No raw score data found"}), 404

        data_matrix = []
        participant_ids = []
        lengths = []

        for doc in docs:
            combined_scores = {}
            for source in doc.get("raw_scores", []):
                combined_scores.update(source.get("data", {}))

            participant_ids.append(doc["participant_id"])
            lengths.append(len(combined_scores))

            for key, value in combined_scores.items():
                if value is not None:
                    variable_participant_counts[key] += 1

            data_matrix.append([combined_scores.get(key, 0.0) for key in sorted(combined_scores)])

        length_counts = Counter(lengths)
        summary = [{"length": length, "count": count} for length, count in length_counts.items()]

        variable_counts = [
            {"variable": key, "count": count}
            for key, count in variable_participant_counts.items()
        ]

        project = AnalysisProject.query.get(project_id)
        if not project:
            return jsonify({"status": "error", "message": "Project not found"}), 404

        selected_variables = project.selected_variables or []

        # Build updated selected_variables with count looked up directly from variable_participant_counts
        updated_selected_variables = []
        for item in selected_variables:
            var_name = normalize_text(item.get("variable"))
            matched_count = variable_participant_counts.get(var_name, 0)
            new_item = item.copy()
            new_item["count"] = matched_count
            updated_selected_variables.append(new_item)

        # Replace selected_variables and commit changes
        project.selected_variables = updated_selected_variables
        db.session.commit()

        return jsonify({
            "status": "success",
            "project_id": project_id,
            "variable_counts": variable_counts,
            "summary": summary,
            "selected_variables": updated_selected_variables
        }), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500



@app.route('/preprocess/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def preprocess(project_id):
    fillNull = request.args.get('fillNull', 'false').lower()
    remove = request.args.get('remove', 'false').lower()

    try:
        project = db.session.get(AnalysisProject, project_id)
        if not project:
            return jsonify({"status": "error", "message": "Project not found"}), 404

        # Update config dict safely
        config = project.config or {}
        config['fillNull'] = (fillNull == "true")
        config['remove'] = (remove == "true")
        project.config = config

        db.session.commit()

        data_matrix = []
        participant_ids = []
        variable_participant_counts = Counter()

        docs = list(RawScoreRecord.find({"project_id": project_id}))
        source_key = "raw_scores"

        if not docs:
            return jsonify({"status": "error", "message": "No raw score data found"}), 404

        # Collect all variable names across all participants
        all_variable_names = set()
        for doc in docs:
            for source in doc.get(source_key, []):
                all_variable_names.update(source.get("data", {}).keys())
        sorted_keys = sorted(all_variable_names)

        # Build data matrix with consistent columns
        for doc in docs:
            combined_scores = {}
            for source in doc.get(source_key, []):
                combined_scores.update(source.get("data", {}))
            row = []
            for k in sorted_keys:
                val = combined_scores.get(k)
                if fillNull == "true":
                    row.append(val if val is not None else 0.0)
                else:
                    row.append(val)
            data_matrix.append(row)
            participant_ids.append(doc["participant_id"])
            # Update participant count per variable
            for key, value in combined_scores.items():
                if value is not None:
                    variable_participant_counts[key] += 1

        # If remove is true and fillNull is not, filter out participants with any missing values
        if remove == "true" and fillNull != "true":
            filtered = [
                (pid, row)
                for pid, row in zip(participant_ids, data_matrix)
                if all(val is not None for val in row)
            ]
            if len(filtered) < 2:
                return jsonify({
                    "status": "error",
                    "message": "Not enough valid participants after filtering"
                }), 400
            participant_ids, data_matrix = zip(*filtered)
            participant_ids = list(participant_ids)
            data_matrix = list(data_matrix)

        # Variable counts logic
        if fillNull == "true" or remove == "true":
            variable_counts = [
                {"variable": key, "count": len(participant_ids)}
                for key in sorted_keys
            ]
        else:
            variable_counts = [
                {"variable": key, "count": sum(row[i] is not None for row in data_matrix)}
                for i, key in enumerate(sorted_keys)
            ]

        # ✅ Update project.selected_variables counts
        selected_variables = project.selected_variables or []
        updated_selected_variables = []
        for item in selected_variables:
            var_name = normalize_text(item.get("variable"))
            matched_count = next(
                (vc["count"] for vc in variable_counts if normalize_text(vc["variable"]) == var_name),
                0
            )
            new_item = item.copy()
            new_item["count"] = matched_count
            updated_selected_variables.append(new_item)

        project.selected_variables = updated_selected_variables
        db.session.commit()

        return jsonify({
            "status": "success",
            "n_participants": len(participant_ids),
            "participant_ids": participant_ids,
            "data_matrix": data_matrix,
            "variable_names": sorted_keys,
            "variable_counts": variable_counts,
            "selected_variables": updated_selected_variables
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route('/compute_silhouette/<int:project_id>/<int:user_id>', methods=['GET'])
@limiter.limit("500 per minute")
def compute_silhouette(project_id, user_id):
    try:
        result = run_silhouette_analysis(project_id, user_id, request.args)
        status_code = 200 if result.get("status", "success") != "error" else 400 if "Inconsistent" in result.get("message", "") else 404
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/compute_clustering/<int:project_id>/<int:n_clusters>', methods=['GET'])
@limiter.limit("500 per minute")
def compute_clustering(project_id, n_clusters):
    config_json = request.args.get('config')
    if not config_json:
        return jsonify({
            "status": "error",
            "error_code": "MISSING_CONFIG",
            "message": "Missing config parameter"
        }), 400

    config = json.loads(config_json)

    try:
        project = AnalysisProject.query.get(project_id)
        if not project:
            return jsonify({
                "status": "error",
                "error_code": "PROJECT_NOT_FOUND",
                "message": f"Project with ID {project_id} not found"
            }), 404

        include_demographics = project.config.get('include_demographics', False)

        data_matrix, participant_ids, all_variable_names, variable_participant_counts, error_msg = load_clustering_data(project_id, config)
        if error_msg:
            return jsonify({
                "status": "error",
                "error_code": "DATA_LOAD_FAILED",
                "message": error_msg
            }), 404

        participant_ids, data_matrix, error_data = validate_clustering_vectors(
            data_matrix, participant_ids, config, variable_participant_counts
        )
        if error_data:
            return jsonify({
                "status": "error",
                "error_code": "INVALID_VECTORS",
                "message": error_data
            }), 400

        result = run_kmeans_clustering(
            data_matrix, participant_ids, all_variable_names, n_clusters, config
        )

        if not isinstance(result, dict):
            return jsonify({
                "status": "error",
                "error_code": "CLUSTERING_FAILED",
                "message": f"Unexpected result type from clustering: {type(result)}"
            }), 500

        if "participant_cluster" not in result:
            return jsonify({
                "status": "error",
                "error_code": "MISSING_CLUSTER_OUTPUT",
                "message": "Clustering result missing 'participant_cluster' key"
            }), 500

        if include_demographics:
            demographics_result = compute_demographics_by_cluster(project_id, result["participant_cluster"])
            result["demographics_by_cluster"] = demographics_result

        return jsonify(result), 200

    except Exception as e:
        return jsonify({
            "status": "error",
            "error_code": "UNEXPECTED_EXCEPTION",
            "message": str(e)
        }), 500

# @app.route('/download_demographics/<int:cluster_id>', methods=['GET'])
# @limiter.limit("500 per minute")
# def download_demographics(cluster_id):
#     cluster_data = AnalysisCluster.query.get(cluster_id)
#     if not cluster_data:
#         return jsonify({"status": "error", "message": "Cluster not found."}), 404

#     if not cluster_data.cluster or "participant_cluster" not in cluster_data.cluster:
#         return jsonify({"status": "error", "message": "Participant cluster data missing."}), 400

#     raw_pairs = cluster_data.cluster.get("participant_cluster")
#     participant_cluster_pairs = [
#         {"participant_id": pid, "cluster": cluster_num}
#         for pid, cluster_num in raw_pairs
#     ]

#     demographics_result = compute_demographics(cluster_data.analysis_project_id, participant_cluster_pairs)

#     if demographics_result.get("status") == "error":
#         return jsonify(demographics_result), 400

#     return jsonify({
#         "status": "success",
#         "message": "Demographics computed successfully!",
#         "demographics": demographics_result
#     }), 200


@app.route('/save_analysis/<int:project_id>', methods=['POST'])
@limiter.limit("500 per minute")
def save_analysis(project_id):
    data = request.get_json()

    parsed_data, error = parse_analysis_data(project_id, data)
    if error:
        return jsonify({"message": error}), 400

    save_analysis_to_db(parsed_data)

    return jsonify({"message": "Analysis results saved successfully!"}), 200


@app.route('/download_cluster/<int:cluster_id>/<int:workspace_id>', methods=['GET'])
@limiter.limit("500 per minute")
def download_cluster(cluster_id, workspace_id):
    headerName = request.args.get('headerName', '')
    includeRespondent = request.args.get('includeRespondent', 'false').lower() == 'true'

    data = get_cluster_data(cluster_id, workspace_id, headerName)

    temp_dir = tempfile.mkdtemp()
    try:
        wb = create_cluster_workbook(data, includeRespondent)

        final_xlsx_path = os.path.join(temp_dir, f'cluster_{cluster_id}_scores.xlsx')
        wb.save(final_xlsx_path)

        return send_file(
            final_xlsx_path,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            download_name=f'cluster_{cluster_id}_scores.xlsx',
            as_attachment=True
        )
    finally:
        shutil.rmtree(temp_dir)

@app.route('/download_respondents/<int:workspace_id>', methods=['GET'])
@limiter.limit("500 per minute")
def download_respondent_data(workspace_id):
    temp_dir = tempfile.mkdtemp()
    try:
        wb = create_respondent_workbook(workspace_id)

        final_xlsx_path = os.path.join(temp_dir, f'respondent_data_workspace_{workspace_id}.xlsx')
        wb.save(final_xlsx_path)

        return send_file(
            final_xlsx_path,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            download_name=f'respondent_data_workspace_{workspace_id}.xlsx',
            as_attachment=True
        )
    finally:
        shutil.rmtree(temp_dir)

def natural_sort_key(text):
    """Convert a string into a list of string and number chunks.
    "z23a" -> ["z", 23, "a"]
    """
    import re
    def atoi(text):
        return int(text) if text.isdigit() else text
    return [atoi(c) for c in re.split(r'(\d+)', text)]

@app.route('/download_fluent_groups_spss/<int:folder_id>', methods=['GET'])
@limiter.limit("500 per minute")
def download_fluent_groups_spss(folder_id):
    try:
        # Query analysis_records directly for fluent_groups and express data
        records = AnalysisRecord.find(
            {"workspace_id": folder_id},
            {
                "participant_id": 1,
                "data": 1
            }
        )

        folder = AnalysisFolder.query.get_or_404(folder_id)
        
        if not records:
            return jsonify({"error": "No analysis records found for this project"}), 404
        
        # Process records to extract fluent_groups and express data
        participant_data = {}
        variable_value_labels = {}
        
        for record in records:
            participant_id = record.get("participant_id")
            if participant_id not in participant_data:
                participant_data[participant_id] = {}
            
            # Extract data from both fluent_groups and express sources
            for data_item in record.get("data", []):
                if data_item.get("source") in ["fluent_groups", "express"]:
                    for response in data_item.get("responses", []):
                        variable = response.get("variable")
                        score = response.get("score")
                        value = response.get("value")
                        
                        if variable and score is not None:
                            # Clean variable name for SPSS compatibility
                            clean_var = clean_var_name(variable)
                            
                            # Store the score as the data value
                            participant_data[participant_id][clean_var] = score
                            
                            # Store value labels (score -> value mapping)
                            if clean_var not in variable_value_labels:
                                variable_value_labels[clean_var] = {}
                            if score not in variable_value_labels[clean_var]:
                                # Handle boolean values: True -> "1", False -> "0"
                                if isinstance(value, bool):
                                    value = "Selected" if value else "Not Selected"
                                elif isinstance(value, str):
                                    # Convert to ASCII-safe characters
                                    try:
                                        # Normalize unicode and convert to ASCII
                                        import unicodedata
                                        value = unicodedata.normalize('NFKD', value)
                                        # Clean up any remaining special characters
                                        value = value.replace('£', 'GBP').replace('€', 'EUR').replace('$', 'USD')
                                        value = value.replace('–', '-').replace('—', '-').replace('…', '...')
                                        value = value.replace('"', '"').replace('"', '"').replace(''', "'").replace(''', "'")
                                        value = value.encode('ascii', 'ignore').decode('ascii')
                                    except Exception:
                                        # If all else fails, just remove non-ASCII characters
                                        value = ''.join(char for char in value if ord(char) < 128)
                                variable_value_labels[clean_var][score] = value
        
        if not participant_data:
            return jsonify({"error": "No fluent groups or express data found"}), 404
        
        # Get all unique variable names
        all_variables = set()
        for participant_vars in participant_data.values():
            all_variables.update(participant_vars.keys())
        
        # Create DataFrame
        data_dict = {'participant_id': list(participant_data.keys())}
        
        # Add all variables to the data dictionary with natural sorting
        for var_name in sorted(all_variables, key=natural_sort_key):
            data_dict[var_name] = []
            for participant_id in participant_data.keys():
                value = participant_data[participant_id].get(var_name)
                data_dict[var_name].append(value)
        
        # Create pandas DataFrame
        df = pd.DataFrame(data_dict)
        
        # Convert all score columns (except participant_id) to Int64 for whole numbers
        for col in df.columns:
            if col != 'participant_id':
                df[col] = df[col].astype('Int64')
        
        # Create temporary directory for the SPSS file
        temp_dir = tempfile.mkdtemp()
        try:
            spss_file_path = os.path.join(temp_dir, f'{folder.name}_SPSS.sav')
            
            # Write to SPSS format using pyreadstat with variable value labels
            pyreadstat.write_sav(df, spss_file_path, variable_value_labels=variable_value_labels)
            
            return send_file(
                spss_file_path,
                mimetype='application/x-spss-sav',
                download_name=f'{folder.name}_SPSS.sav',
                as_attachment=True
            )
        finally:
            shutil.rmtree(temp_dir)
            
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/healthcheck', methods=['GET'])
def healthcheck():
    # Return a simple status message with HTTP 200
    return jsonify(status="healthy"), 200

@app.route('/project/<int:project_id>', methods=['GET'])
def project(project_id):
    try:
        matched_scores, folder_id = _get_matched_scores(project_id, False)
        folder = AnalysisFolder.query.get_or_404(folder_id)

        # Sort 'act' and 'fast' lists alphabetically
        for key in ['act', 'fast']:
            if key in folder.variables and isinstance(folder.variables[key], list):
                folder.variables[key].sort(key=lambda x: x.lower() if isinstance(x, str) else "")

        return jsonify({
            "folder": matched_scores
        })

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        }), 500



@app.route('/ping', methods=['GET'], endpoint='ping')
@limiter.limit("5 per minute")
def ping():
    app.logger.debug('test')
    try:
        db.session.execute(text('SELECT 1'))
        return f'\n\n----------- Connection successful!-----------'
    except Exception as e:
        return '\n\n----------- Connection failed ! ERROR: ' + str(e)


@app.route('/charting', methods=['POST'])
@limiter.limit("500 per minute")
def chart():
    data = request.get_json()
    if not data:
        return {"error": "No JSON payload received"}, 400

    categories = data.get('categories')
    positive_categories = data.get('positiveCategories')
    negative_categories = data.get('negativeCategories')

    if not categories or not positive_categories or not negative_categories:
        return {"error": "Missing required category lists"}, 400

    # Colors
    darkgreen = to_rgb('#006400')
    lightgreen = to_rgb('#90EE90')
    darkred = to_rgb('#8B0000')
    lightred = to_rgb('#FF7F7F')
    darkgray = to_rgb('#36454F')
    lightgray = to_rgb('#A9A9A9')

    images_base64 = {}

    def plot_radar(values, categories_to_plot, title):
        num_vars = len(categories_to_plot)
        angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
        cat_values = [values[categories.index(cat)] for cat in categories_to_plot]
        cat_values += cat_values[:1]
        angles += angles[:1]

        fig, ax = plt.subplots(figsize=(7, 7), dpi=100, subplot_kw=dict(polar=True))

        ax.scatter(0, 0, color='white', s=300, zorder=10)
        ax.text(0, 0, '0', color='black', fontsize=9, fontweight='bold', ha='center', va='center', zorder=11)

        for i in range(num_vars):
            max_value = cat_values[i]
            sig = 'ns' if 47 <= max_value <= 53 else 's'

            if sig == 'ns':
                start_color, end_color = lightgray, darkgray
            else:
                if max_value > 50:
                    start_color, end_color = lightgreen, darkgreen
                elif max_value < 50:
                    start_color, end_color = lightred, darkred
                else:
                    start_color, end_color = lightgray, darkgray

            for j in range(int(max_value)):
                ratio = j / max_value if max_value != 0 else 0
                color = (
                    start_color[0] + (end_color[0] - start_color[0]) * ratio,
                    start_color[1] + (end_color[1] - start_color[1]) * ratio,
                    start_color[2] + (end_color[2] - start_color[2]) * ratio,
                )
                ax.plot([angles[i], angles[i]], [j, j + 1], color=color, linewidth=8, zorder=3)

            ax.scatter(angles[i], max_value, color=end_color, s=400, zorder=5)
            ax.text(angles[i], max_value, str(max_value), color='white', fontsize=8, fontweight='bold', ha='center', va='center', zorder=6)

        ax.set_yticklabels([])
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(categories_to_plot, fontsize=9, fontweight='bold')

        fig.canvas.draw()

        for label in ax.get_xticklabels():
            label.set_path_effects([PathEffects.withStroke(linewidth=3, foreground='white')])

        ax.set_ylim(0, 100)
        yticks = [25, 50, 75, 100]
        for tick in yticks:
            text = ax.text(np.pi / 2, tick, str(tick), color='black', fontsize=9, fontweight='bold', ha='center', va='center')
            text.set_path_effects([PathEffects.withStroke(linewidth=3, foreground='white')])

        ax.set_title(title, fontsize=14, fontweight='bold', pad=20)
        plt.tight_layout()

        buf = io.BytesIO()
        fig.savefig(buf, format='png', dpi=300)
        plt.close(fig)
        buf.seek(0)
        img_base64 = base64.b64encode(buf.read()).decode('utf-8')
        return img_base64

    # Keys to process for charts with custom display titles
    chart_keys = {
        'implicit': 'Implicit',
        'explicit': 'Explicit',
        'implicitExplicit': 'Implicit*Explicit'
    }

    input_filename = data.get('inputFilename', 'output')

    for key, display_label in chart_keys.items():
        values = data.get(key)
        if not values or not isinstance(values, list) or len(values) != len(categories):
            continue  # skip if invalid

        safe_key = key.replace('*', 'x')

        pos_img = plot_radar(values, positive_categories, f'{display_label} — Positive Attributes')
        neg_img = plot_radar(values, negative_categories, f'{display_label} — Negative Attributes')

        images_base64[f'{input_filename}_{safe_key}_Positive'] = pos_img
        images_base64[f'{input_filename}_{safe_key}_Negative'] = neg_img

    return {"images": images_base64}

@app.route('/save_demographic/<int:project_id>', methods=['POST'])
@limiter.limit("500 per minute")
def save_demographic(project_id):
    data = request.get_json()

    if not data:
        return jsonify({"error": "No data provided"}), 400

    try:
        project = db.session.query(AnalysisProject).filter_by(id=project_id, deleted_at=None).one()
    except NoResultFound:
        return jsonify({"error": "Project not found"}), 404

    project.demographic_variables = data

    db.session.commit()

    return jsonify({"message": "Demographic variables saved successfully", "demographic_variables": project.demographic_variables}), 200
    

@app.route('/demographics/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def demographics(project_id):
    try:
        # Fetch matched scores and related analysis folder
        matched_scores, folder_id = _get_matched_values(project_id, True)
        folder = AnalysisFolder.query.get_or_404(folder_id)

        act_items = get_filtered_items(folder, matched_scores, "act")
        fast_items = get_filtered_items(folder, matched_scores, "fast")
        express_items = get_filtered_items(folder, matched_scores, "express")
        fluent_items = get_filtered_items(folder, matched_scores, "fluent_groups")

        participant_ids, act_array = build_value_matrix(matched_scores, act_items)
        _, fast_array = build_value_matrix(matched_scores, fast_items)
        _, express_array = build_value_matrix(matched_scores, express_items)
        _, fluent_array = build_value_matrix(matched_scores, fluent_items)

        records = build_value_records(
            project_id, participant_ids,
            act_array, act_items,
            fast_array, fast_items,
            express_array, express_items,
            fluent_array, fluent_items,
            key_name="demographics"
        )


        collection = DemographicRecord.get_collection()

        # Remove existing records for this project first
        collection.delete_many({"project_id": project_id})

        # Insert records into the collection if available
        if records:
            collection.insert_many(records)

        return jsonify({
            "status": "success",
            "message": f"{len(records)} z-score records inserted for project {project_id}",
            "project_id": project_id
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/save_settings/<int:project_id>', methods=['POST'])
@limiter.limit("500 per minute")
def save_settings(project_id):
    data = request.get_json()

    if not data:
        return jsonify({"error": "No data provided"}), 400

    try:
        project = db.session.query(AnalysisProject).filter_by(id=project_id, deleted_at=None).one()
    except NoResultFound:
        return jsonify({"error": "Project not found"}), 404


    # Update config with new flags, preserving existing keys
    if not project.config:
        project.config = {}

    project.config["include_mean_scores"] = data.get("includeMean", True)
    project.config["include_top_variables"] = data.get("includeTopVar", True)
    project.config["include_demographics"] = data.get("includeDemo", True)

    db.session.commit()

    return jsonify({
        "message": "Demographic variables and config saved successfully"
    }), 200
    
@app.route('/compute_demo/<int:project_id>', methods=['POST'])
@limiter.limit("500 per minute")
def compute_demo(project_id):
    data = request.get_json()

    # Validate input
    if not data or 'details' not in data or 'ids' not in data['details']:
        return jsonify({"status": "error", "message": "Invalid data"}), 400

    ids = data['details']['ids'].split(',')
    total_participants = len(ids)

    # Fetch selected variables from SQL
    project = AnalysisProject.query.get(project_id)
    if not project:
        return jsonify({"status": "error", "message": "Project not found"}), 404

    selected_variables = project.selected_variables or []
    if not selected_variables:
        return jsonify({"status": "error", "message": "No selected variables found"}), 400

    # Fetch participant documents from Mongo
    docs = list(RawScoreRecord.find({
        "project_id": project_id,
        "participant_id": {"$in": ids}
    }))

    if not docs:
        return jsonify({"status": "error", "message": "No matching participants found"}), 404

    # Initialize result object
    result = {
        "filter_name": data['name'],
        "data": []
    }

    # Process each selected variable
    for var_config in selected_variables:
        source = var_config.get('source')
        var_name = var_config.get('variable')
        value_counter = Counter()

        for doc in docs:
            raw_scores = doc.get('raw_scores', [])

            # Check matching source
            for score_entry in raw_scores:
                if score_entry.get('source') == source:
                    data_dict = score_entry.get('data', {})
                    if var_name in data_dict:
                        value = data_dict[var_name]
                        value_counter[value] += 1
                    break  # stop after first matching source

        # Build result list for this variable
        var_result = []
        for value, count in value_counter.items():
            percentage = round((count / total_participants) * 100, 2)
            var_result.append({
                "value": value,
                "counts": count,
                "percentage": percentage
            })

        # Append to main result
        result["data"].append({
            "base": total_participants,
            "var_name": var_name,
            "result": var_result
        })

    return jsonify(result), 200

@app.route('/compute_ranking/<int:project_id>', methods=['POST'])
@limiter.limit("500 per minute")
def compute_ranking(project_id):
    data = request.get_json()

    # Validate input
    if not data or 'details' not in data or 'ids' not in data['details']:
        return jsonify({"status": "error", "message": "Invalid data"}), 400

    ids = data['details']['ids'].split(',')
    total_participants = len(ids)

    # Fetch selected variables from SQL
    project = AnalysisProject.query.get(project_id)
    if not project:
        return jsonify({"status": "error", "message": "Project not found"}), 404

    selected_variables = project.selected_variables or []
    if not selected_variables:
        return jsonify({"status": "error", "message": "No selected variables found"}), 400

    # Fetch participant documents from Mongo
    docs = list(RawScoreRecord.find({
        "project_id": project_id,
        "participant_id": {"$in": ids}
    }))

    if not docs:
        return jsonify({"status": "error", "message": "No matching participants found"}), 404

    # Initialize result object
    result = {
        "filter_name": data['name'],
        "base": total_participants,
        "data": []
    }

    # Process each selected variable
    for var_config in selected_variables:
        source = var_config.get('source')
        var_name = var_config.get('variable')
        value_counter = Counter()

        for doc in docs:
            raw_scores = doc.get('raw_scores', [])
            for score_entry in raw_scores:
                if score_entry.get('source') == source:
                    data_dict = score_entry.get('data', {})
                    if var_name in data_dict:
                        value = data_dict[var_name]
                        if isinstance(value, (int, float)) and value != 0:
                            value_counter[value] += 1
                    break  # stop after first matching source


        # Build result list for this variable with ranking score
        var_result = []

        # Sort values numerically or lexicographically
        sorted_values = sorted(value_counter.keys())
        max_rank = len(sorted_values)

        total_ranking_score = 0  # 👈 add this to track total for the variable

        for idx, value in enumerate(sorted_values):
            count = value_counter[value]
            percentage = round((count / total_participants) * 100, 2)
            rank_multiplier = max_rank - idx
            ranking_score = count * rank_multiplier

            total_ranking_score += ranking_score  # 👈 accumulate total score

            var_result.append({
                "value": value,
                "counts": count,
                "percentage": percentage,
                "ranking_score": ranking_score
            })

        # Append to main result
        result["data"].append({
            "var_name": var_name,
            "total_ranking_score": total_ranking_score,  # 👈 include total score here
            "result": var_result
        })


    return jsonify(result), 200


@app.route('/trim/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def trim(project_id):
    method = request.args.get('method', 'custom').lower()
    start = request.args.get('start')
    end = request.args.get('end')
    trim_emotional = request.args.get('trimEmotional', 'false').lower() == 'true'
    trim_functional = request.args.get('trimFunctional', 'false').lower() == 'true'

    EMOTIONAL_VARS = set(map(str.lower, [
        'calm', 'protected', 'secure', 'safe', 'comforted', 'supported', 'like i belong',
        'engaged', 'connected', 'accepted', 'involved', 'valued', 'like i am having fun',
        'happy', 'carefree', 'relaxed', 'wonderful', 'a sense of enjoyment', 'excited',
        'inspired', 'adventurous', 'stimulated', 'creative', 'energised', 'confident',
        'strong', 'independent', 'successful', 'influential', 'free', 'in control',
        'efficient', 'organised', 'practical', 'sensible', 'uncomplicated'
    ]))

    def get_variable_type(name):
        parts = name.split(":")
        clean = parts[-1].strip().lower() if len(parts) > 1 else name.strip().lower()
        return "Emotional" if clean in EMOTIONAL_VARS else "Functional"

    try:
        docs = list(RawScoreRecord.find({"project_id": project_id}))
        if not docs:
            return jsonify({"status": "error", "message": "No raw score data found"}), 404

        project = db.session.get(AnalysisProject, project_id)
        if not project:
            return jsonify({"status": "error", "message": "Project not found"}), 404

        # Save trimming config
        config = project.config or {}
        config.update({
            'trimming_method': method,
            'custom_start': start,
            'custom_end': end,
            'trimEmotional': trim_emotional,
            'trimFunctional': trim_functional
        })
        project.config = config
        db.session.commit()

        attribute_type_map = {}
        for doc in docs:
            for source in doc.get("raw_scores", []):
                for var in source.get("data", {}).keys():
                    if var not in attribute_type_map:
                        attribute_type_map[var] = get_variable_type(var)

        total_attributes_by_type = defaultdict(set)
        for var_name, var_type in attribute_type_map.items():
            total_attributes_by_type[var_type].add(var_name)

        emotional_attributes = total_attributes_by_type.get("Emotional", set())
        functional_attributes = total_attributes_by_type.get("Functional", set())

        # Prepare for original (untrimmed) counts
        original_participant_answered_counts_emotional = []
        original_participant_answered_counts_functional = []
        original_attribute_response_counts_emotional = Counter()
        original_attribute_response_counts_functional = Counter()

        # Always collect original (untrimmed) stats
        for doc in docs:
            participant_id = doc.get("participant_id")
            combined_scores = {}
            for source in doc.get("raw_scores", []):
                combined_scores.update(source.get("data", {}))

            emotional_count = sum(1 for k, v in combined_scores.items() if k in emotional_attributes and v == 1)
            functional_count = sum(1 for k, v in combined_scores.items() if k in functional_attributes and v == 1)

            if emotional_count > 0:
                original_participant_answered_counts_emotional.append({
                    "participant_id": participant_id,
                    "varcount_answered": emotional_count
                })
                original_attribute_response_counts_emotional[emotional_count] += 1

            if functional_count > 0:
                original_participant_answered_counts_functional.append({
                    "participant_id": participant_id,
                    "varcount_answered": functional_count
                })
                original_attribute_response_counts_functional[functional_count] += 1

        # Now, apply trimming only to the selected type
        participant_answered_counts_emotional = []
        attribute_response_counts_emotional = Counter()
        participant_answered_counts_functional = []
        attribute_response_counts_functional = Counter()

        # Emotional trimming
        if trim_emotional and method == "custom" and start and end:
            for doc in docs:
                participant_id = doc.get("participant_id")
                combined_scores = {}
                for source in doc.get("raw_scores", []):
                    combined_scores.update(source.get("data", {}))
                emotional_count = sum(1 for k, v in combined_scores.items() if k in emotional_attributes and v == 1)
                if emotional_count > 0 and not (int(start) <= emotional_count <= int(end)):
                    participant_answered_counts_emotional.append({
                        "participant_id": participant_id,
                        "varcount_answered": emotional_count
                    })
                    attribute_response_counts_emotional[emotional_count] += 1
        elif trim_emotional and method == "iqr":
            emotional_counts = []
            for doc in docs:
                combined_scores = {}
                for source in doc.get("raw_scores", []):
                    combined_scores.update(source.get("data", {}))
                emotional_count = sum(1 for k, v in combined_scores.items() if k in emotional_attributes and v == 1)
                if emotional_count > 0:
                    emotional_counts.append(emotional_count)
            if emotional_counts:
                q1 = np.percentile(emotional_counts, 25)
                q3 = np.percentile(emotional_counts, 75)
                iqr = q3 - q1
                lower = int(q1 - 1 * iqr)
                upper = int(q3 + 1 * iqr)
                for doc in docs:
                    participant_id = doc.get("participant_id")
                    combined_scores = {}
                    for source in doc.get("raw_scores", []):
                        combined_scores.update(source.get("data", {}))
                    emotional_count = sum(1 for k, v in combined_scores.items() if k in emotional_attributes and v == 1)
                    if emotional_count > 0 and lower <= emotional_count <= upper:
                        participant_answered_counts_emotional.append({
                            "participant_id": participant_id,
                            "varcount_answered": emotional_count
                        })
                        attribute_response_counts_emotional[emotional_count] += 1
            else:
                participant_answered_counts_emotional = []
                attribute_response_counts_emotional = Counter()
        else:
            participant_answered_counts_emotional = list(original_participant_answered_counts_emotional)
            attribute_response_counts_emotional = Counter(original_attribute_response_counts_emotional)

        # Functional trimming
        if trim_functional and method == "custom" and start and end:
            for doc in docs:
                participant_id = doc.get("participant_id")
                combined_scores = {}
                for source in doc.get("raw_scores", []):
                    combined_scores.update(source.get("data", {}))
                functional_count = sum(1 for k, v in combined_scores.items() if k in functional_attributes and v == 1)
                if functional_count > 0 and not (int(start) <= functional_count <= int(end)):
                    participant_answered_counts_functional.append({
                        "participant_id": participant_id,
                        "varcount_answered": functional_count
                    })
                    attribute_response_counts_functional[functional_count] += 1
        elif trim_functional and method == "iqr":
            functional_counts = []
            for doc in docs:
                combined_scores = {}
                for source in doc.get("raw_scores", []):
                    combined_scores.update(source.get("data", {}))
                functional_count = sum(1 for k, v in combined_scores.items() if k in functional_attributes and v == 1)
                if functional_count > 0:
                    functional_counts.append(functional_count)
            if functional_counts:
                q1 = np.percentile(functional_counts, 25)
                q3 = np.percentile(functional_counts, 75)
                iqr = q3 - q1
                lower = int(q1 - 1 * iqr)
                upper = int(q3 + 1 * iqr)
                for doc in docs:
                    participant_id = doc.get("participant_id")
                    combined_scores = {}
                    for source in doc.get("raw_scores", []):
                        combined_scores.update(source.get("data", {}))
                    functional_count = sum(1 for k, v in combined_scores.items() if k in functional_attributes and v == 1)
                    if functional_count > 0 and lower <= functional_count <= upper:
                        participant_answered_counts_functional.append({
                            "participant_id": participant_id,
                            "varcount_answered": functional_count
                        })
                        attribute_response_counts_functional[functional_count] += 1
            else:
                participant_answered_counts_functional = []
                attribute_response_counts_functional = Counter()
        else:
            participant_answered_counts_functional = list(original_participant_answered_counts_functional)
            attribute_response_counts_functional = Counter(original_attribute_response_counts_functional)

        # Format summary tables
        total_emotional = len(emotional_attributes)
        total_functional = len(functional_attributes)

        attribute_summary_table_emotional = [
            {"attributes_answered": f"{count}/{total_emotional}", "respondent_count": n}
            for count, n in sorted(attribute_response_counts_emotional.items())
        ]
        attribute_summary_table_functional = [
            {"attributes_answered": f"{count}/{total_functional}", "respondent_count": n}
            for count, n in sorted(attribute_response_counts_functional.items())
        ]
        attribute_summary_individual_emotional = participant_answered_counts_emotional if trim_emotional else original_participant_answered_counts_emotional
        attribute_summary_individual_functional = participant_answered_counts_functional if trim_functional else original_participant_answered_counts_functional

        variable_counts = []
        for var_name, var_type in attribute_type_map.items():
            count = 0
            for doc in docs:
                for source in doc.get("raw_scores", []):
                    val = source.get("data", {}).get(var_name)
                    if val == 1:
                        count += 1
            variable_counts.append({
                "variable_name": var_name,
                "count": count,
                "variable_type": var_type
            })
            
        
        return jsonify({
            "status": "success",
            "attribute_summary_table_emotional": attribute_summary_table_emotional,
            "attribute_summary_table_functional": attribute_summary_table_functional,
            "attribute_summary_individual_emotional": attribute_summary_individual_emotional,
            "attribute_summary_individual_functional": attribute_summary_individual_functional,
            "attribute_summary_meta": {
                "total_attributes_by_type": {
                    "Emotional": total_emotional,
                    "Functional": total_functional
                },
                "total_respondents": len(docs)
            },
            "variable_counts": variable_counts 
        })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/mean_score/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def compute_mean_score(project_id):
    try:
        is_reselect = request.args.get('isReselect', 'true').lower()

        reward_groups = json.loads(request.args.get('reward_groups', '[]'))
        engagement_groups = json.loads(request.args.get('engagement_groups', '[]'))
        functional_groups = json.loads(request.args.get('functional_groups', '[]'))

        if is_reselect == "false":
            return jsonify({
                "status": "exists",
                "message": f"Mean score records already exist for project {project_id}",
                "project_id": project_id
            })

        matched_scores, folder_id = _get_matched_scores(project_id, False)
        folder = AnalysisFolder.query.get_or_404(folder_id)

        def flatten_group(group, source_name):
            items = []
            for g in group:
                group_name = g["name"]
                for attr in g["attributes"]:
                    items.append({
                        "source": source_name,
                        "group_name": group_name,
                        "variable_name": attr
                    })
            return items

        reward_items = flatten_group(reward_groups, "reward")
        engagement_items = flatten_group(engagement_groups, "engagement")
        functional_items = flatten_group(functional_groups, "functional")

        all_items = reward_items + engagement_items + functional_items
        variable_names = [x["variable_name"] for x in all_items]

        # Build score matrix
        participant_ids, score_matrix = build_score_matrix(matched_scores, variable_names)

        # Build path_variables per participant
        mongo_records = []
        for idx, pid in enumerate(participant_ids):
            sources = {
                "reward": [],
                "engagement": [],
                "functional": []
            }

            for i, item in enumerate(all_items):
                sources[item["source"]].append({
                    "group_name": item["group_name"],
                    "variable_name": item["variable_name"],
                    "score": score_matrix[idx][i]
                })

            path_variables = []
            for source, data in sources.items():
                path_variables.append({
                    "source": source,
                    "data": data
                })

            mongo_records.append({
                "project_id": project_id,
                "participant_id": pid,
                "path_variables": path_variables
            })

        if not mongo_records:
            return jsonify({
                "status": "error",
                "message": "No records to insert — check attribute mappings."
            }), 400

        collection = PathScore.get_collection()
        collection.delete_many({"project_id": project_id})
        collection.insert_many(mongo_records)

        return jsonify({
            "status": "success",
            "message": f"{len(mongo_records)} participant path scores inserted",
            "project_id": project_id
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/run_path_regression/<int:project_id>', methods=['GET'])
@limiter.limit("500 per minute")
def run_path_regression(project_id):
    try:
        # 1. Load participant records from MongoDB
        participant_records = list(PathScore.find({"project_id": project_id}))

        if not participant_records:
            return jsonify({'status': 'error', 'message': 'No participant records found.'}), 404

        # 2. Convert to DataFrame format
        df = compute_mean_scores(participant_records)

        # 3. Pivot into wide format
        df_pivoted, reward_cols, engagement_cols, functional_cols = pivot_scores(df)

       # ✅ Correct direction: Functional → Engagement
        fn_en_results = run_multiple_regression(df_pivoted, functional_cols, engagement_cols, reward_cols, engagement_cols, functional_cols)

        # ✅ Correct direction: Engagement → Reward
        en_re_results = run_multiple_regression(df_pivoted, engagement_cols, reward_cols, reward_cols, engagement_cols, functional_cols)

        fn_to_en_attributes = run_multiple_regression(df_pivoted, functional_cols, engagement_cols, reward_cols, engagement_cols, functional_cols)

        # ✅ Regress merged group EN1/EN2 to attributes in RE1/RE2
        en_to_re_attributes = run_multiple_regression(df_pivoted, engagement_cols, reward_cols, reward_cols, engagement_cols, functional_cols)

        # ✅ Regress merged group EN1/EN2 to individual functional attributes (Path Diagram 2 style)
        en_to_fn_attributes = run_multiple_regression(df_pivoted, engagement_cols, functional_cols, reward_cols, engagement_cols, functional_cols)


        # Final output (combine raw and grouped)
        all_results = fn_en_results + en_re_results + fn_to_en_attributes + en_to_re_attributes + en_to_fn_attributes

        grouped_results = group_regression_by_group_name(all_results)

        return jsonify({
            'status': 'success',
            'project_id': project_id,
            'regressions': all_results,
            'grouped_regressions': grouped_results
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


#FastAPI routes
@app.get("/summary_data/{project_id}")
@limiter.limit("500/minute")
async def summary_data(project_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        variable_participant_counts = Counter()
        docs = list(RawScoreRecord.find({"project_id": project_id}))

        if not docs:
            raise HTTPException(status_code=404, detail="No raw score data found")

        data_matrix = []
        participant_ids = []
        lengths = []

        for doc in docs:
            combined_scores = {}
            for source in doc.get("raw_scores", []):
                combined_scores.update(source.get("data", {}))

            participant_ids.append(doc["participant_id"])
            lengths.append(len(combined_scores))

            for key, value in combined_scores.items():
                if value is not None:
                    variable_participant_counts[key] += 1

            data_matrix.append([combined_scores.get(key, 0.0) for key in sorted(combined_scores)])

        length_counts = Counter(lengths)
        summary = [{"length": length, "count": count} for length, count in length_counts.items()]

        variable_counts = [
            {"variable": key, "count": count}
            for key, count in variable_participant_counts.items()
        ]

        project = db.get(AnalysisProject, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        selected_variables = project.selected_variables or []

        # Build updated selected_variables with count looked up directly from variable_participant_counts
        updated_selected_variables = []
        for item in selected_variables:
            var_name = normalize_text(item.get("variable"))
            matched_count = variable_participant_counts.get(var_name, 0)
            new_item = item.copy()
            new_item["count"] = matched_count
            updated_selected_variables.append(new_item)

        # Replace selected_variables and commit changes
        project.selected_variables = updated_selected_variables
        db.commit()

        return JSONResponse({
            "status": "success",
            "project_id": project_id,
            "variable_counts": variable_counts,
            "summary": summary,
            "selected_variables": updated_selected_variables
        })

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/preprocess/{project_id}")
@limiter.limit("500/minute")
async def preprocess(project_id: int, request: Request, fillNull: str = "false", remove: str = "false", db: Session = Depends(get_db)):
    try:
        project = db.get(AnalysisProject, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Update config dict safely
        config = project.config or {}
        config['fillNull'] = (fillNull.lower() == "true")
        config['remove'] = (remove.lower() == "true")
        project.config = config

        db.commit()

        data_matrix = []
        participant_ids = []
        variable_participant_counts = Counter()

        docs = list(RawScoreRecord.find({"project_id": project_id}))
        source_key = "raw_scores"

        if not docs:
            raise HTTPException(status_code=404, detail="No raw score data found")

        # Collect all variable names across all participants
        all_variable_names = set()
        for doc in docs:
            for source in doc.get(source_key, []):
                all_variable_names.update(source.get("data", {}).keys())
        sorted_keys = sorted(all_variable_names)

        # Build data matrix with consistent columns
        for doc in docs:
            combined_scores = {}
            for source in doc.get(source_key, []):
                combined_scores.update(source.get("data", {}))
            row = []
            for k in sorted_keys:
                val = combined_scores.get(k)
                if fillNull.lower() == "true":
                    row.append(val if val is not None else 0.0)
                else:
                    row.append(val)
            data_matrix.append(row)
            participant_ids.append(doc["participant_id"])
            # Update participant count per variable
            for key, value in combined_scores.items():
                if value is not None:
                    variable_participant_counts[key] += 1

        # If remove is true and fillNull is not, filter out participants with any missing values
        if remove.lower() == "true" and fillNull.lower() != "true":
            filtered = [
                (pid, row)
                for pid, row in zip(participant_ids, data_matrix)
                if all(val is not None for val in row)
            ]
            if len(filtered) < 2:
                raise HTTPException(status_code=400, detail="Not enough valid participants after filtering")
            participant_ids, data_matrix = zip(*filtered)
            participant_ids = list(participant_ids)
            data_matrix = list(data_matrix)

        # Variable counts logic
        if fillNull.lower() == "true" or remove.lower() == "true":
            variable_counts = [
                {"variable": key, "count": len(participant_ids)}
                for key in sorted_keys
            ]
        else:
            variable_counts = [
                {"variable": key, "count": sum(row[i] is not None for row in data_matrix)}
                for i, key in enumerate(sorted_keys)
            ]

        # Update project.selected_variables counts
        selected_variables = project.selected_variables or []
        updated_selected_variables = []
        for item in selected_variables:
            var_name = normalize_text(item.get("variable"))
            matched_count = next(
                (vc["count"] for vc in variable_counts if normalize_text(vc["variable"]) == var_name),
                0
            )
            new_item = item.copy()
            new_item["count"] = matched_count
            updated_selected_variables.append(new_item)

        project.selected_variables = updated_selected_variables
        db.commit()

        return JSONResponse({
            "status": "success",
            "n_participants": len(participant_ids),
            "participant_ids": participant_ids,
            "data_matrix": data_matrix,
            "variable_names": sorted_keys,
            "variable_counts": variable_counts,
            "selected_variables": updated_selected_variables
        })

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/charting")
@limiter.limit("500/minute")
async def chart(request: Request, chart_data: ChartRequest):
    categories = chart_data.categories
    positive_categories = chart_data.positiveCategories
    negative_categories = chart_data.negativeCategories

    if not categories or not positive_categories or not negative_categories:
        raise HTTPException(status_code=400, detail="Missing required category lists")

    # Colors
    darkgreen = to_rgb('#006400')
    lightgreen = to_rgb('#90EE90')
    darkred = to_rgb('#8B0000')
    lightred = to_rgb('#FF7F7F')
    darkgray = to_rgb('#36454F')
    lightgray = to_rgb('#A9A9A9')

    images_base64 = {}

    def plot_radar(values, categories_to_plot, title):
        num_vars = len(categories_to_plot)
        angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
        cat_values = [values[categories.index(cat)] for cat in categories_to_plot]
        cat_values += cat_values[:1]
        angles += angles[:1]

        fig, ax = plt.subplots(figsize=(7, 7), dpi=100, subplot_kw=dict(polar=True))

        ax.scatter(0, 0, color='white', s=300, zorder=10)
        ax.text(0, 0, '0', color='black', fontsize=9, fontweight='bold', ha='center', va='center', zorder=11)

        for i in range(num_vars):
            max_value = cat_values[i]
            sig = 'ns' if 47 <= max_value <= 53 else 's'

            if sig == 'ns':
                start_color, end_color = lightgray, darkgray
            else:
                if max_value > 50:
                    start_color, end_color = lightgreen, darkgreen
                elif max_value < 50:
                    start_color, end_color = lightred, darkred
                else:
                    start_color, end_color = lightgray, darkgray

            for j in range(int(max_value)):
                ratio = j / max_value if max_value != 0 else 0
                color = (
                    start_color[0] + (end_color[0] - start_color[0]) * ratio,
                    start_color[1] + (end_color[1] - start_color[1]) * ratio,
                    start_color[2] + (end_color[2] - start_color[2]) * ratio,
                )
                ax.plot([angles[i], angles[i]], [j, j + 1], color=color, linewidth=8, zorder=3)

            ax.scatter(angles[i], max_value, color=end_color, s=400, zorder=5)
            ax.text(angles[i], max_value, str(max_value), color='white', fontsize=8, fontweight='bold', ha='center', va='center', zorder=6)

        ax.set_yticklabels([])
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(categories_to_plot, fontsize=9, fontweight='bold')

        fig.canvas.draw()

        for label in ax.get_xticklabels():
            label.set_path_effects([PathEffects.withStroke(linewidth=3, foreground='white')])

        ax.set_ylim(0, 100)
        yticks = [25, 50, 75, 100]
        for tick in yticks:
            text = ax.text(np.pi / 2, tick, str(tick), color='black', fontsize=9, fontweight='bold', ha='center', va='center')
            text.set_path_effects([PathEffects.withStroke(linewidth=3, foreground='white')])

        ax.set_title(title, fontsize=14, fontweight='bold', pad=20)
        plt.tight_layout()

        buf = io.BytesIO()
        fig.savefig(buf, format='png', dpi=300)
        plt.close(fig)
        buf.seek(0)
        img_base64 = base64.b64encode(buf.read()).decode('utf-8')
        return img_base64

    # Keys to process for charts with custom display titles
    chart_keys = {
        'implicit': 'Implicit',
        'explicit': 'Explicit',
        'implicitExplicit': 'Implicit*Explicit'
    }

    input_filename = chart_data.inputFilename

    for key, display_label in chart_keys.items():
        values = getattr(chart_data, key, None)
        if not values or not isinstance(values, list) or len(values) != len(categories):
            continue  # skip if invalid

        safe_key = key.replace('*', 'x')

        pos_img = plot_radar(values, positive_categories, f'{display_label} — Positive Attributes')
        neg_img = plot_radar(values, negative_categories, f'{display_label} — Negative Attributes')

        images_base64[f'{input_filename}_{safe_key}_Positive'] = pos_img
        images_base64[f'{input_filename}_{safe_key}_Negative'] = neg_img

    return {"images": images_base64}

@app.post("/save_demographic/{project_id}")
@limiter.limit("500/minute")
async def save_demographic(project_id: int, request: Request, demographic_data: DemographicSaveRequest, db: Session = Depends(get_db)):
    try:
        project = db.query(AnalysisProject).filter_by(id=project_id, deleted_at=None).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Convert the Pydantic model to dict for storage
        demographic_data_dict = {"selectedDemoVars": [var.dict() for var in demographic_data.selectedDemoVars]}
        project.demographic_variables = demographic_data_dict
        db.commit()
        
        return {
            "message": "Demographic variables saved successfully",
            "demographic_variables": project.demographic_variables
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/demographics/{project_id}")
@limiter.limit("500/minute")
async def demographics(project_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        # Fetch matched scores and related analysis folder
        matched_scores, folder_id = _get_matched_values(project_id, True, db)
        folder = db.get(AnalysisFolder, folder_id)
        if not folder:
            raise HTTPException(status_code=404, detail="Analysis folder not found")

        act_items = get_filtered_items(folder, matched_scores, "act")
        fast_items = get_filtered_items(folder, matched_scores, "fast")
        express_items = get_filtered_items(folder, matched_scores, "express")
        fluent_items = get_filtered_items(folder, matched_scores, "fluent_groups")

        participant_ids, act_array = build_value_matrix(matched_scores, act_items)
        _, fast_array = build_value_matrix(matched_scores, fast_items)
        _, express_array = build_value_matrix(matched_scores, express_items)
        _, fluent_array = build_value_matrix(matched_scores, fluent_items)

        records = build_value_records(
            project_id, participant_ids,
            act_array, act_items,
            fast_array, fast_items,
            express_array, express_items,
            fluent_array, fluent_items,
            key_name="demographics"
        )

        collection = DemographicRecord.get_collection()

        # Remove existing records for this project first
        collection.delete_many({"project_id": project_id})

        # Insert records into the collection if available
        if records:
            collection.insert_many(records)

        return {
            "status": "success",
            "message": f"{len(records)} demographic records inserted for project {project_id}",
            "project_id": project_id
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/project/{project_id}")
@limiter.limit("500/minute")
async def get_project(project_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        project = db.get(AnalysisProject, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Convert project to dict for JSON serialization
        project_data = {
            "id": project.id,
            "name": project.name,
            "config": project.config,
            "selected_variables": project.selected_variables,
            "demographic_variables": project.demographic_variables,
            "filter_variables": project.filter_variables,
            "analysis_folders_id": project.analysis_folders_id,
            "created_at": project.created_at.isoformat() if project.created_at else None,
            "updated_at": project.updated_at.isoformat() if project.updated_at else None
        }
        
        return project_data
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/save_settings/{project_id}")
@limiter.limit("500/minute")
async def save_settings(project_id: int, request: Request, settings_data: SettingsSaveRequest, db: Session = Depends(get_db)):
    try:
        project = db.query(AnalysisProject).filter_by(id=project_id, deleted_at=None).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Update project config with settings
        config = project.config or {}
        config.update({
            "includeMean": settings_data.includeMean,
            "includeTopVar": settings_data.includeTopVar,
            "includeDemo": settings_data.includeDemo
        })
        project.config = config
        db.commit()
        
        return {
            "message": "Settings saved successfully",
            "config": project.config
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/compute_silhouette/{project_id}/{user_id}")
@limiter.limit("500/minute")
async def compute_silhouette(project_id: int, user_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        # Convert request.args to dict for the helper function
        args_dict = dict(request.query_params)
        result = run_silhouette_analysis(project_id, user_id, args_dict)
        
        # Determine status code based on result
        if result.get("status", "success") == "error":
            if "Inconsistent" in result.get("message", ""):
                raise HTTPException(status_code=400, detail=result.get("message", "Bad request"))
            else:
                raise HTTPException(status_code=404, detail=result.get("message", "Not found"))
        
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/compute_clustering/{project_id}/{n_clusters}")
@limiter.limit("500/minute")
async def compute_clustering(project_id: int, n_clusters: int, request: Request, config: str = None, db: Session = Depends(get_db)):
    try:
        if not config:
            raise HTTPException(status_code=400, detail="Missing config parameter")
        
        # Parse config JSON
        try:
            config_data = json.loads(config)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON in config parameter")
        
        # Load clustering data
        clustering_data = load_clustering_data(project_id, config_data)
        if not clustering_data:
            raise HTTPException(status_code=404, detail="No clustering data found")
        
        data_matrix, participant_ids, all_variable_names, config_clean = clustering_data
        
        # Validate clustering vectors
        validated_data = validate_clustering_vectors(data_matrix, participant_ids, config_clean, {})
        if not validated_data:
            raise HTTPException(status_code=400, detail="Clustering validation failed")
        
        data_matrix, participant_ids, config_clean = validated_data
        
        # Run k-means clustering
        result = run_kmeans_clustering(data_matrix, participant_ids, all_variable_names, n_clusters, config_clean)
        
        return convert_numpy_to_json(result)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/save_analysis/{project_id}")
@limiter.limit("500/minute")
async def save_analysis(project_id: int, request: Request, analysis_data: AnalysisSaveRequest, db: Session = Depends(get_db)):
    try:
        # Parse analysis data
        parsed_data, error = parse_analysis_data(project_id, analysis_data.data)
        if error:
            raise HTTPException(status_code=400, detail=error)
        
        # Save to database
        save_analysis_to_db(parsed_data, db)
        
        return {
            "status": "success",
            "message": "Analysis saved successfully",
            "project_id": project_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/compute_demo/{project_id}")
@limiter.limit("500/minute")
async def compute_demo(project_id: int, request: Request, demo_data: ComputeDemoRequest, db: Session = Depends(get_db)):
    try:
        # Get project
        project = db.get(AnalysisProject, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Process demographic computation
        # This would need the specific demographic computation logic from the Flask app
        result = compute_demographics_by_cluster(project_id, demo_data.details)
        
        return convert_numpy_to_json(result)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/compute_ranking/{project_id}")
@limiter.limit("500/minute")
async def compute_ranking(project_id: int, request: Request, ranking_data: ComputeRankingRequest, db: Session = Depends(get_db)):
    try:
        # Get project
        project = db.get(AnalysisProject, project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # This would contain the ranking computation logic from the Flask app
        # For now, return a placeholder response
        return {
            "status": "success",
            "message": "Ranking computation completed",
            "project_id": project_id,
            "name": ranking_data.name,
            "details": ranking_data.details
        }
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/z_score/{project_id}")
@limiter.limit("500/minute")
async def compute_zscore(project_id: int, request: Request, isReselect: str = "true", db: Session = Depends(get_db)):
    try:
        if isReselect.lower() == "false":
            return JSONResponse({
                "status": "exists",
                "message": f"Z-score records already exist for project {project_id}",
                "project_id": project_id
            })

        # Fetch matched scores and related analysis folder
        matched_scores, folder_id = _get_matched_scores(project_id, False, db)
        folder = db.get(AnalysisFolder, folder_id)
        if not folder:
            raise HTTPException(status_code=404, detail="Analysis folder not found")

        # Get filtered items for act, fast, and express platforms
        act_items = get_filtered_items(folder, matched_scores, "act")
        fast_items = get_filtered_items(folder, matched_scores, "fast")
        express_items = get_filtered_items(folder, matched_scores, "express")
        fluent_items = get_filtered_items(folder, matched_scores, "fluent_groups")

        # Build score matrices for each platform
        participant_ids, act_array = build_score_matrix(matched_scores, act_items)
        _, fast_array = build_score_matrix(matched_scores, fast_items)
        _, express_array = build_score_matrix(matched_scores, express_items)
        _, fluent_array = build_score_matrix(matched_scores, fluent_items)

        # Compute z-scores for each matrix
        act_zscores = zscore(act_array, axis=0, nan_policy='omit')
        fast_zscores = zscore(fast_array, axis=0, nan_policy='omit')
        express_zscores = zscore(express_array, axis=0, nan_policy='omit')

        # Build z-score records for all platforms
        records = build_score_records(
            project_id, participant_ids,
            act_zscores, act_items,
            fast_zscores, fast_items,
            express_zscores, express_items,
            fluent_array, fluent_items,
            key_name="zscores"
        )

        collection = ZScoreRecord.get_collection()

        # Remove existing records for this project first
        collection.delete_many({"project_id": project_id})

        # Insert records into the collection if available
        if records:
            collection.insert_many(records)

        return JSONResponse({
            "status": "success",
            "message": f"{len(records)} z-score records inserted for project {project_id}",
            "project_id": project_id
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/variables_scores/{workspace_id}")
@limiter.limit("500/minute")
async def variables_scores(workspace_id: int, request: Request, db: Session = Depends(get_db)):
    # Fetch folder via SQLAlchemy
    folder = db.query(AnalysisFolder).filter(AnalysisFolder.id == workspace_id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="AnalysisFolder not found")

    if not folder.variables:
        raise HTTPException(status_code=404, detail="No variables data found in this folder")

    variables_data = folder.variables
    formatted_vars = []

    # Process Fluent variables
    fluent_vars = variables_data.get('fluent_groups', [])
    for fluent in fluent_vars:
        formatted_vars.append({
            fluent.get('variable'): fluent.get('values')
        })

    # Process Express variables
    express_vars = variables_data.get('express', [])
    for express in express_vars:
        formatted_vars.append({
            express.get('variable'): express.get('values')
        })

    return JSONResponse(formatted_vars)

def create_excel_with_charts(charts, workspace_name):
    """Create Excel file with native charts using openpyxl"""
    from openpyxl import Workbook
    from openpyxl.chart import PieChart, BarChart, Reference
    from openpyxl.chart.series import DataPoint
    from openpyxl.utils import get_column_letter
    from openpyxl.styles import Font, Alignment
    import tempfile
    
    # Create workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Survey_Charts"
    
    # Set up layout parameters
    charts_per_row = 2
    chart_height = 20
    data_width = 4  # columns for data table
    chart_width = 10  # columns for chart
    spacing = 2  # spacing between chart sections
    
    current_row = 1
    
    for chart_index, chart in enumerate(charts):
        try:
            # Calculate position for this chart
            row_num = (chart_index // charts_per_row)
            col_num = chart_index % charts_per_row
            
            start_row = current_row + (row_num * (chart_height + 3))
            start_col = 1 + (col_num * (data_width + chart_width + spacing))
            
            # Add chart title
            title_cell = ws.cell(row=start_row, column=start_col)
            title_cell.value = chart.get('title', f'Chart {chart_index + 1}')
            title_cell.font = Font(bold=True, size=12)
            title_cell.alignment = Alignment(horizontal='center')
            
            # Merge title cells
            ws.merge_cells(
                start_row=start_row, 
                start_column=start_col, 
                end_row=start_row, 
                end_column=start_col + data_width - 1
            )
            
            # Add data headers
            header_row = start_row + 1
            ws.cell(row=header_row, column=start_col, value="Label")
            ws.cell(row=header_row, column=start_col + 1, value="Count")
            ws.cell(row=header_row, column=start_col + 2, value="Percentage")
            
            # Style headers
            for col in range(start_col, start_col + 3):
                cell = ws.cell(row=header_row, column=col)
                cell.font = Font(bold=True)
            
            # Add chart data
            data_start_row = header_row + 1
            chart_data = chart.get('data', [])
            
            for i, data_point in enumerate(chart_data):
                data_row = data_start_row + i
                ws.cell(row=data_row, column=start_col, value=data_point.get('label', ''))
                ws.cell(row=data_row, column=start_col + 1, value=data_point.get('count', 0))
                ws.cell(row=data_row, column=start_col + 2, value=data_point.get('percentage', 0))
            
            if chart_data:  # Only create chart if there's data
                # Create chart based on type
                chart_type = chart.get('config', {}).get('type', 'column')
                
                if chart_type == 'pie':
                    excel_chart = PieChart()
                    excel_chart.title = chart.get('title', f'Chart {chart_index + 1}')
                    
                    # Data references for pie chart
                    labels = Reference(
                        ws, 
                        min_col=start_col, 
                        min_row=data_start_row, 
                        max_row=data_start_row + len(chart_data) - 1
                    )
                    
                    data_ref = Reference(
                        ws,
                        min_col=start_col + 2,  # Use percentage data
                        min_row=data_start_row,
                        max_row=data_start_row + len(chart_data) - 1
                    )
                    
                    excel_chart.add_data(data_ref)
                    excel_chart.set_categories(labels)
                    
                else:
                    # Bar/Column chart
                    excel_chart = BarChart()
                    excel_chart.type = "col" if chart_type == 'column' else "bar"
                    excel_chart.title = chart.get('title', f'Chart {chart_index + 1}')
                    excel_chart.y_axis.title = 'Percentage (%)'
                    excel_chart.x_axis.title = 'Responses'
                    
                    # Data references for bar/column chart
                    labels = Reference(
                        ws,
                        min_col=start_col,
                        min_row=data_start_row,
                        max_row=data_start_row + len(chart_data) - 1
                    )
                    
                    data_ref = Reference(
                        ws,
                        min_col=start_col + 2,  # Use percentage data
                        min_row=header_row,  # Include header
                        max_row=data_start_row + len(chart_data) - 1
                    )
                    
                    excel_chart.add_data(data_ref, titles_from_data=True)
                    excel_chart.set_categories(labels)
                
                # Position the chart
                chart_cell = get_column_letter(start_col + data_width + 1) + str(start_row + 1)
                excel_chart.anchor = chart_cell
                
                # Set chart size
                excel_chart.width = chart_width * 1.2  # Adjust width
                excel_chart.height = chart_height * 0.8  # Adjust height
                
                # Add chart to worksheet
                ws.add_chart(excel_chart)
                
        except Exception as e:
            app.logger.error(f'Error creating chart {chart_index}: {str(e)}')
            continue
    
    # Auto-adjust column widths
    for column_cells in ws.columns:
        length = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[get_column_letter(column_cells[0].column)].width = min(length + 2, 50)
    
    # Save to temporary file
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx')
    wb.save(temp_file.name)
    temp_file.close()
    
    return temp_file.name

@app.route('/generate_excel_charts', methods=['POST'])
@limiter.limit("100 per minute")
def generate_excel_charts():
    """Generate Excel file with native charts from chart data"""
    try:
        data = request.get_json()
        
        if not data or 'charts' not in data:
            return jsonify({"error": "No chart data provided"}), 400
            
        charts = data['charts']
        workspace_name = data.get('workspace_name', 'Survey_Charts')
        
        if not charts:
            return jsonify({"error": "No charts to process"}), 400
            
        # Create Excel file with charts
        excel_file = create_excel_with_charts(charts, workspace_name)
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'charts_{workspace_name}_{timestamp}.xlsx'
        
        return send_file(
            excel_file,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            download_name=filename,
            as_attachment=True
        )
        
    except Exception as e:
        app.logger.error(f'Excel chart generation error: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({
            "error": f"Failed to generate Excel file: {str(e)}"
        }), 500


@app.route('/background_remover', methods=['POST'])
@limiter.limit("50 per minute")
def background_remover():
    """
    Accepts an uploaded image file and returns a processed image (background removed).

    Frontend (Vue/TS) sends:
        FormData -> { file: <blob> }  as multipart/form-data
        POST `${baseURL}/background_remover`
        responseType: "blob"
    """
    try:
        # Ensure a file was sent in the multipart form data
        if 'file' not in request.files:
            return jsonify({"error": "No file field in request"}), 400

        file = request.files['file']

        if file.filename == '': 
            return jsonify({"error": "No file selected"}), 400

        # Open the uploaded image with Pillow
        input_image = Image.open(file.stream)
        
        # Remove background using rembg
        output_image = remove(input_image)
        
        # Save the processed image to a BytesIO buffer
        img_io = io.BytesIO()
        output_image.save(img_io, format='PNG')
        img_io.seek(0)

        return send_file(
            img_io,
            mimetype='image/png',
            as_attachment=False,
            download_name='background_removed.png'
        )

    except Exception as e:
        app.logger.error(f'Background remover error: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Failed to process image: {str(e)}"}), 500


@app.route('/image_enhancer', methods=['POST'])
@limiter.limit("50 per minute")
def image_enhancer():
    """
    Accepts an uploaded image file and returns an enhanced image.

    Frontend (Vue/TS) sends:
        FormData -> { file: <blob>, brightness?: number, contrast?: number, sharpness?: number, color?: number }
        POST `${baseURL}/image-enhancer`
        responseType: "blob"
    
    Enhancement parameters (optional, default to 1.0):
        - brightness: 0.0 (black) to 2.0+ (brighter), default 1.0
        - contrast: 0.0 (gray) to 2.0+ (more contrast), default 1.0
        - sharpness: 0.0 (blurred) to 2.0+ (sharper), default 1.0
        - color: 0.0 (B&W) to 2.0+ (more saturated), default 1.0
    """
    try:
        # Ensure a file was sent in the multipart form data
        if 'file' not in request.files:
            return jsonify({"error": "No file field in request"}), 400

        file = request.files['file']

        if file.filename == '':
            return jsonify({"error": "No file selected"}), 400

        # Get enhancement parameters from form data (optional)
        brightness = float(request.form.get('brightness', 1.0))
        contrast = float(request.form.get('contrast', 1.0))
        sharpness = float(request.form.get('sharpness', 1.0))
        color = float(request.form.get('color', 1.0))

        # Open the uploaded image with Pillow
        input_image = Image.open(file.stream).convert("RGB")
        
        # Apply enhancements
        enhancer = ImageEnhance.Brightness(input_image)
        enhanced = enhancer.enhance(brightness)
        
        enhancer = ImageEnhance.Contrast(enhanced)
        enhanced = enhancer.enhance(contrast)
        
        enhancer = ImageEnhance.Sharpness(enhanced)
        enhanced = enhancer.enhance(sharpness)
        
        enhancer = ImageEnhance.Color(enhanced)
        output_image = enhancer.enhance(color)
        
        # Save the processed image to a BytesIO buffer
        img_io = io.BytesIO()
        output_image.save(img_io, format='PNG')
        img_io.seek(0)

        return send_file(
            img_io,
            mimetype='image/png',
            as_attachment=False,
            download_name='enhanced.png'
        )

    except ValueError as e:
        app.logger.error(f'Image enhancer parameter error: {str(e)}')
        return jsonify({"error": f"Invalid parameter value: {str(e)}"}), 400
    except Exception as e:
        app.logger.error(f'Image enhancer error: {str(e)}')
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Failed to enhance image: {str(e)}"}), 500


if __name__ == "__main__":
    port = int(os.environ.get('PORT', 5001))
    app.run(debug=True, host='0.0.0.0', port=port)
