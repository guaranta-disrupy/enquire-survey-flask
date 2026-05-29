import re
import operator
import ast
import datetime
import requests # type: ignore
import os
import logging
from functools import wraps
from app.db.sql import get_db, SessionLocal, Crosstab, Record, ActRecord, Workspace, Widget, Survey, ClusterWorkspace, User, Team, ClusterSummary, AnalysisProject, AnalysisFolder, AnalysisCluster, PathAnalysis, Filter, Group
from app.db.mongo import AnalysisRecord, ZScoreRecord, RawScoreRecord, AdvancedRawDataRecord
import numpy as np
from collections import Counter
import matplotlib.pyplot as plt
import seaborn as sns
import base64
import io
from PIL import Image
# Flask imports removed for FastAPI compatibility
from datetime import datetime, timezone
from scipy import stats
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler
import pandas as pd
import unicodedata
from app.db.sql import ActVariable


def normalize_text(text):
    if not isinstance(text, str):
        return text

    text = unicodedata.normalize("NFKC", text)
    text = text.replace('\u00A0', ' ')
    text = text.replace('\u202F', ' ')
    text = text.strip()

    # Remove spaces before and after forward slashes
    text = re.sub(r'\s*/\s*', '/', text)

    colon_indices = [i for i, c in enumerate(text) if c == ':']
    colon_count = len(colon_indices)

    if colon_count == 1:
        idx = colon_indices[0]
        text = text[:idx+1] + text[idx+1:].lower()

    elif colon_count == 2:
        idx1, idx2 = colon_indices
        text = (text[:idx1+1] +
                text[idx1+1:idx2].upper() +
                text[idx2:idx2+1] +
                text[idx2+1:].lower())

    # Capitalize standalone 'i' to 'I'
    text = re.sub(r'\bi\b', 'I', text)

    return text

def _get_matched_scores(project_id, condition, db_session=None):
    # Get the SQL project or 404
    if db_session is None:
        db_session = SessionLocal()
        should_close = True
    else:
        should_close = False
    
    try:
        project = db_session.get(AnalysisProject, project_id)
        if not project:
            raise ValueError(f"No AnalysisProject found with id={project_id}")
        
        if project.config.get('tags') == 'Clustering':
            filters = project.filter_variables or []  # list of dicts or empty list
        else:
            filters = project.config.get('selectedFilters', [])
        folder_id = project.analysis_folders_id

        if condition:
            variable_names = {
                var.get('variable') for var in project.demographic_variables.get('selectedDemoVars') if var.get('variable')
            }
        else:
            variable_names = {
                var.get('variable') for var in project.selected_variables if var.get('variable')
            }

        # Build base query with workspace_id and selected variables
        base_query = {
            "workspace_id": folder_id,
            "data.responses": {
                "$elemMatch": {
                    "variable": {"$in": list(variable_names)}
                }
            }
        }

        # If filters exist and not empty, add filter conditions
        if filters:
            filter_conditions = []
            for f in filters:
                var = f.get("variable")
                score = f.get("score")
                if var is not None and score is not None:
                    filter_conditions.append({"variable": var, "score": score})

            if filter_conditions:
                base_query = {
                    "workspace_id": folder_id,
                    "$and": [
                        {
                            "data.responses": {
                                "$elemMatch": {
                                    "variable": {"$in": list(variable_names)}
                                }
                            }
                        },
                        {
                            "data.responses": {
                                "$elemMatch": {
                                    "$or": filter_conditions
                                }
                            }
                        }
                    ]
                }

        # Query MongoDB
        records = AnalysisRecord.find(
            base_query,
            {
                "participant_id": 1,
                "data.source": 1,
                "data.responses.variable": 1,
                "data.responses.score": 1
            }
        )

        participant_data = {}

        for doc in records:
            participant_id = doc.get("participant_id")
            if participant_id not in participant_data:
                participant_data[participant_id] = []

            for data_item in doc.get("data", []):
                source = data_item.get("source")

                for response in data_item.get("responses", []):
                    var = response.get("variable")
                    if var in variable_names:
                        raw_score = response.get("score")

                        # Convert score to int or float if possible
                        score = raw_score
                        if isinstance(raw_score, str):
                            try:
                                score = float(raw_score) if '.' in raw_score else int(raw_score)
                            except ValueError:
                                pass

                        # Adjust score for source "fast"
                        if source == "fast" and isinstance(score, (int, float)):
                            score -= 1

                        participant_data[participant_id].append({
                            "var": var,
                            "score": score
                        })

        matched_scores = [
            {"participant_id": pid, "data": data}
            for pid, data in participant_data.items()
        ]

        return matched_scores, folder_id
    finally:
        if should_close:
            db_session.close()

def _get_matched_values(project_id, condition, db_session=None):
    # Get the SQL project or 404
    if db_session is None:
        db_session = SessionLocal()
        should_close = True
    else:
        should_close = False
    
    try:
        project = db_session.get(AnalysisProject, project_id)
        if not project:
            raise ValueError(f"No AnalysisProject found with id={project_id}")
        filters = project.filter_variables or []  # list of dicts or empty list
        folder_id = project.analysis_folders_id

        if condition:
            variable_names = {
                var.get('variable') for var in project.demographic_variables.get('selectedDemoVars') if var.get('variable')
            }
        else:
            variable_names = {
                var.get('variable') for var in project.selected_variables if var.get('variable')
            }

        # Build base query with workspace_id and selected variables
        base_query = {
            "workspace_id": folder_id,
            "data.responses": {
                "$elemMatch": {
                    "variable": {"$in": list(variable_names)}
                }
            }
        }

        # If filters exist and not empty, add filter conditions
        if filters:
            filter_conditions = []
            for f in filters:
                var = f.get("variable")
                value = f.get("value")
                if var is not None and value is not None:
                    filter_conditions.append({"variable": var, "value": value})

            if filter_conditions:
                base_query = {
                    "workspace_id": folder_id,
                    "$and": [
                        {
                            "data.responses": {
                                "$elemMatch": {
                                    "variable": {"$in": list(variable_names)}
                                }
                            }
                        },
                        {
                            "data.responses": {
                                "$elemMatch": {
                                    "$or": filter_conditions
                                }
                            }
                        }
                    ]
                }

        # Query MongoDB
        records = AnalysisRecord.find(
            base_query,
            {
                "participant_id": 1,
                "data.source": 1,
                "data.responses.variable": 1,
                "data.responses.value": 1,
                "data.responses.score": 1
            }
        )

        participant_data = {}

        for doc in records:
            participant_id = doc.get("participant_id")
            if participant_id not in participant_data:
                participant_data[participant_id] = []

            for data_item in doc.get("data", []):
                source = data_item.get("source")

                for response in data_item.get("responses", []):
                    var = response.get("variable")
                    if var in variable_names:
                        raw_value = response.get("value")
                        score = response.get("score")

                        # Convert value to numeric if possible
                        value = raw_value
                        if isinstance(raw_value, (int, float)):
                            value = raw_value
                        elif isinstance(raw_value, str):
                            try:
                                value = float(raw_value) if '.' in raw_value else int(raw_value)
                            except ValueError:
                                value = raw_value  # keep as string if not a number

                        participant_data[participant_id].append({
                            "var": var,
                            "value": value,
                            "score": score
                        })

        matched_scores = [
            {"participant_id": pid, "data": data}
            for pid, data in participant_data.items()
        ]

        return matched_scores, folder_id
    finally:
        if should_close:
            db_session.close()


def get_filtered_items(folder, matched_scores, key):
    original = [
        normalize_text(v["variable"])
        for v in folder.variables.get(key, [])
    ]
    all_matched = {
        normalize_text(entry["var"])
        for p in matched_scores
        for entry in p.get("data", [])
    }
    return sorted([v for v in original if v in all_matched], key=str.lower)


def build_score_matrix(matched_scores, items):
    matrix = []
    participant_ids = []
    for p in matched_scores:
        participant_ids.append(p["participant_id"])
        var_scores = {
            normalize_text(entry["var"]): entry["score"]
            for entry in p.get("data", [])
        }
        matrix.append([var_scores.get(var, np.nan) for var in items])
    return participant_ids, np.array(matrix, dtype=np.float64)

def build_value_matrix(matched_scores, items):
    matrix = []
    participant_ids = []

    for p in matched_scores:
        participant_ids.append(p["participant_id"])
        var_scores = {
            normalize_text(entry["var"]): [str(entry["value"]), str(entry["score"]) if entry.get("score") is not None else ""]
            for entry in p.get("data", [])
        }
        matrix.append([var_scores.get(var, ["", ""]) for var in items])

    return participant_ids, np.array(matrix, dtype=object)


def build_score_records(project_id, participant_ids, 
                        act_array, act_items, 
                        fast_array, fast_items, 
                        express_array, express_items, 
                        fluent_array, fluent_items,
                        key_name):
    now = datetime.now(timezone.utc)
    records = []
    for i, pid in enumerate(participant_ids):
        record = {
            "project_id": project_id,
            "participant_id": pid,
            key_name: [
                {
                    "source": "act",
                    "data": {
                        var: float(f"{act_array[i][j]:.4f}") if not np.isnan(act_array[i][j]) else None
                        for j, var in enumerate(act_items)
                    }
                },
                {
                    "source": "fast",
                    "data": {
                        var: float(f"{fast_array[i][j]:.4f}") if not np.isnan(fast_array[i][j]) else None
                        for j, var in enumerate(fast_items)
                    }
                },
                {
                    "source": "express",
                    "data": {
                        var: float(f"{express_array[i][j]:.4f}") if not np.isnan(express_array[i][j]) else None
                        for j, var in enumerate(express_items)
                    }
                },
                {
                    "source": "fluent_groups",
                    "data": {
                        var: float(f"{fluent_array[i][j]:.4f}") if not np.isnan(fluent_array[i][j]) else None
                        for j, var in enumerate(fluent_items)
                    }
                }
            ],
            "created_at": now,
            "updated_at": now
        }
        records.append(record)
    return records

def build_value_records(project_id, participant_ids, 
                        act_array, act_items, 
                        fast_array, fast_items, 
                        express_array, express_items, 
                        fluent_array, fluent_items,
                        key_name):
    now = datetime.now(timezone.utc)
    records = []

    for i, pid in enumerate(participant_ids):
        record = {
            "project_id": project_id,
            "participant_id": pid,
            key_name: [
                {
                    "source": "act",
                    "data": {
                        var: [
                            str(act_array[i][j][0]) if act_array[i][j][0] not in [None, "nan"] else "",
                            str(act_array[i][j][1]) if act_array[i][j][1] not in [None, "nan"] else ""
                        ]
                        for j, var in enumerate(act_items)
                    }
                },
                {
                    "source": "fast",
                    "data": {
                        var: [
                            str(fast_array[i][j][0]) if fast_array[i][j][0] not in [None, "nan"] else "",
                            str(fast_array[i][j][1]) if fast_array[i][j][1] not in [None, "nan"] else ""
                        ]
                        for j, var in enumerate(fast_items)
                    }
                },
                {
                    "source": "express",
                    "data": {
                        var: [
                            str(express_array[i][j][0]) if express_array[i][j][0] not in [None, "nan"] else "",
                            str(express_array[i][j][1]) if express_array[i][j][1] not in [None, "nan"] else ""
                        ]
                        for j, var in enumerate(express_items)
                    }
                },
                {
                    "source": "fluent_groups",
                    "data": {
                        var: [
                            str(fluent_array[i][j][0]) if fluent_array[i][j][0] not in [None, "nan"] else "",
                            str(fluent_array[i][j][1]) if fluent_array[i][j][1] not in [None, "nan"] else ""
                        ]
                        for j, var in enumerate(fluent_items)
                    }
                }
            ],
            "created_at": now,
            "updated_at": now
        }
        records.append(record)

    return records



def _get_all_scores(workspace_id):
    participant_data = {}

    # Query MongoDB for all records for this workspace
    records = AnalysisRecord.find(
        {"workspace_id": workspace_id},
        {
            "participant_id": 1,
            "data.source": 1,
            "data.responses.variable": 1,
            "data.responses.score": 1
        }
    )

    for doc in records:
        participant_id = doc.get("participant_id")
        if participant_id not in participant_data:
            participant_data[participant_id] = []

        for data_item in doc.get("data", []):
            source = data_item.get("source")

            for response in data_item.get("responses", []):
                var = response.get("variable")
                raw_score = response.get("score")

                # Try converting to a numeric type
                score = raw_score
                if isinstance(raw_score, str):
                    try:
                        score = float(raw_score) if '.' in raw_score else int(raw_score)
                    except ValueError:
                        pass  # Leave as-is if conversion fails

                # Subtract 1 if source is "fast" and score is numeric
                if source == "fast" and isinstance(score, (int, float)):
                    score -= 1

                participant_data[participant_id].append({
                    "var": var,
                    "score": score
                })

    # Format output
    all_scores = [
        {"participant_id": pid, "data": data}
        for pid, data in participant_data.items()
    ]

    return all_scores

def all_scores(workspace_id):
    participant_data = {}

    # Query MongoDB for all records for this workspace
    records = AnalysisRecord.find(
        {"workspace_id": workspace_id},
        {
            "participant_id": 1,
            "data.source": 1,
            "data.responses.variable": 1,
            "data.responses.score": 1
        }
    )

    for doc in records:
        participant_id = doc.get("participant_id")
        if participant_id not in participant_data:
            participant_data[participant_id] = {}

        for data_item in doc.get("data", []):
            source = data_item.get("source")

            for response in data_item.get("responses", []):
                var = response.get("variable")
                raw_score = response.get("score")

                # Try converting to a numeric type
                score = raw_score
                if isinstance(raw_score, str):
                    try:
                        score = float(raw_score) if '.' in raw_score else int(raw_score)
                    except ValueError:
                        pass  # Leave as-is if conversion fails

                # Subtract 1 if source is "fast" and score is numeric
                if source == "fast" and isinstance(score, (int, float)):
                    score -= 1

                # Initialize variable list if not present
                if var not in participant_data[participant_id]:
                    participant_data[participant_id][var] = set()

                participant_data[participant_id][var].add(score)

    # Format output
    all_scores = []
    for pid, var_scores in participant_data.items():
        data_list = []
        for var, scores in var_scores.items():
            data_list.append({
                "variable": var,
                "scores": list(scores)  # unique scores per variable
            })
        all_scores.append({
            "participant_id": pid,
            "data": data_list
        })

    return all_scores

def clean_var_name(var):
    # Strip HTML tags from the variable
    if isinstance(var, str):
        # Remove HTML tags using regex
        var = re.sub(r'<[^>]+>', '', var)
        # Remove extra whitespace that might be left after tag removal
        var = re.sub(r'\s+', ' ', var).strip()
    
    # Remove 'Group:' if it appears at the start
    if var.startswith("Group:"):
        var = var[len("Group:"):].strip()
    parts = var.split(":")
    if len(parts) >= 3:
        var = ":".join(parts[-2:]).strip()
    else:
        var = var.strip()
    
    # Clean for SPSS compatibility - remove/replace illegal characters
    if isinstance(var, str):
        # Replace spaces, colons, and other problematic characters with underscores
        var = re.sub(r'[^a-zA-Z0-9_]', '_', var)
        # Remove leading digits (SPSS variable names cannot start with numbers)
        var = re.sub(r'^[0-9]+', '', var)
        # Remove multiple consecutive underscores
        var = re.sub(r'_+', '_', var)
        # Remove leading/trailing underscores
        var = var.strip('_')
        # Ensure the variable name is not empty after cleaning
        if not var:
            var = 'VAR'
        # Limit length to 64 characters (SPSS limit)
        if len(var) > 64:
            var = var[:64]
    
    return var

def compute_mean_scores(participant_records):
    records = []
    for doc in participant_records:
        pid = doc.get('participant_id')
        if not pid:
            continue

        path_variables = doc.get('path_variables', [])
        for block in path_variables:
            data_list = block.get('data', [])

            # If data is not a list, skip
            if not isinstance(data_list, list):
                print("Skipping invalid data block:", data_list)
                continue

            for d in data_list:
                if isinstance(d, dict) and all(k in d for k in ('group_name', 'variable_name', 'score')):
                    records.append({
                        'participant_id': pid,
                        'source': block.get('source'),
                        'group_name': d['group_name'],
                        'variable_name': d['variable_name'],
                        'score': d['score']
                    })

                else:
                    print("⚠️ Skipping malformed entry:", d)

    df = pd.DataFrame(records)
    print(f"Mean scores DataFrame created with shape: {df.shape}")
    
    # Debug: Check for duplicates in the raw data
    if not df.empty:
        duplicate_check = df.groupby(['participant_id', 'source', 'group_name', 'variable_name']).size()
        duplicates = duplicate_check[duplicate_check > 1]
        if not duplicates.empty:
            print(f"Debug: Found {len(duplicates)} duplicate combinations in compute_mean_scores:")
            for (pid, src, gname, vname), count in duplicates.head(5).items():
                print(f"  Participant {pid}, Source {src}, Group {gname}, Variable {vname}: {count} entries")
                # Show the actual duplicate values
                dup_data = df[(df['participant_id'] == pid) & 
                             (df['source'] == src) & 
                             (df['group_name'] == gname) & 
                             (df['variable_name'] == vname)]
                print(f"    Scores: {dup_data['score'].tolist()}")
    
    return df


def pivot_scores(df):
    # 🔍 Combine group name and variable for more detailed columns
    df['variable_full'] = df['group_name'] + ": " + df['variable_name']

    # Pivot by participant_id vs each group:attribute variable
    pivoted = df.pivot(index='participant_id', columns='variable_full', values='score').dropna()
    
    # Extract columns by source (you can also match via df['group'] if needed)
    reward_cols = df[df['source'] == 'reward']['variable_full'].unique().tolist()
    engagement_cols = df[df['source'] == 'engagement']['variable_full'].unique().tolist()
    functional_cols = df[df['source'] == 'functional']['variable_full'].unique().tolist()

    return pivoted, reward_cols, engagement_cols, functional_cols


def run_multiple_regression(
    df,
    source_cols,
    target_cols,
    reward_cols,
    engagement_cols,
    functional_cols,
    spend_cols=None,
    use_zscore=False,
    df_for_pvals=None,
):
    results = []

    # Build full lookup for group source (reward/engagement/functional)
    source_lookup = {}
    for col in reward_cols:
        source_lookup[col] = 'reward'
    for col in engagement_cols:
        source_lookup[col] = 'engagement'
    for col in functional_cols:
        source_lookup[col] = 'functional'
    # Optional spend columns
    if spend_cols:
        for col in spend_cols:
            source_lookup[col] = 'spend'

    # Extract mapping: "Group: Variable" → Variable Name (keep original variable names)
    variable_name_lookup = {}
    for col in df.columns:
        prefix, name = col.split(':', 1) if ':' in col else (col, col)
        variable_name_lookup[col] = name.strip()

    # If a separate DataFrame is provided for p-values (e.g., raw scores), use it
    df_pvals = df_for_pvals if df_for_pvals is not None else df

    for target in target_cols:
        # Prepare raw design matrices and remove NaN values
        # Create a mask for rows that don't have NaN in any of the required columns
        required_cols = source_cols + [target]
        # Valid rows for beta computations (based on df)
        valid_mask_beta = df[required_cols].notna().all(axis=1)
        # Valid rows for p-value computations (based on df_pvals)
        valid_mask_pvals = df_pvals[required_cols].notna().all(axis=1)
        
        if not valid_mask_beta.any() and not valid_mask_pvals.any():
            # Skip this target if no valid data points
            continue

        # Matrices for p-values (always from df_pvals)
        if valid_mask_pvals.any():
            X_raw = df_pvals.loc[valid_mask_pvals, source_cols].values
            y_raw = df_pvals.loc[valid_mask_pvals, target].values
        else:
            # Fallback to df if df_for_pvals had no valid rows
            X_raw = df.loc[valid_mask_beta, source_cols].values
            y_raw = df.loc[valid_mask_beta, target].values

        # Fit raw model (used for std errors and p-values)
        model_raw = LinearRegression().fit(X_raw, y_raw)
        raw_coef = model_raw.coef_

        # Compute p-values and standard deviations from RAW model
        n, k = X_raw.shape
        y_pred_raw = model_raw.predict(X_raw)
        residuals = y_raw - y_pred_raw
        dof = n - k - 1
        mse = np.sum(residuals**2) / dof if dof > 0 else np.nan

        try:
            var_b_raw = mse * np.linalg.inv(X_raw.T @ X_raw).diagonal()
            se_b_raw = np.sqrt(var_b_raw)
        except np.linalg.LinAlgError:
            se_b_raw = np.full_like(raw_coef, np.nan)

        with np.errstate(divide='ignore', invalid='ignore'):
            t_stats_raw = np.divide(raw_coef, se_b_raw, out=np.full_like(raw_coef, np.nan), where=se_b_raw != 0)
        p_values_raw = [2 * (1 - stats.t.cdf(np.abs(t), df=dof)) if not np.isnan(t) else np.nan for t in t_stats_raw]

        # Compute beta on standardized data only if requested
        if use_zscore:
            # Use the df (not df_pvals) for beta coefficients to match the caller's intention
            # Recreate design matrices for beta computation from df
            X_beta = df.loc[valid_mask_beta, source_cols].values if valid_mask_beta.any() else None
            y_beta = df.loc[valid_mask_beta, target].values if valid_mask_beta.any() else None

            if X_beta is not None and y_beta is not None and X_beta.shape[0] > 0:
                scaler_X = StandardScaler()
                scaler_y = StandardScaler()
                X_std = scaler_X.fit_transform(X_beta)
                y_std = scaler_y.fit_transform(y_beta.reshape(-1, 1)).ravel()
                model_std = LinearRegression().fit(X_std, y_std)
                coef_to_report = model_std.coef_
                beta_type = "standardized"
            else:
                # Fallback: report raw coefficients if standardization data not available
                coef_to_report = raw_coef
                beta_type = "raw"
        else:
            coef_to_report = raw_coef
            beta_type = "raw"

        for idx, source in enumerate(source_cols):
            p_val = p_values_raw[idx]
            results.append({
                "predictor": re.split(r':', source)[0].strip(),
                "outcome": re.split(r':', target)[0].strip(),
                "predictor_source": source_lookup.get(source, 'unknown'),
                "outcome_source": source_lookup.get(target, 'unknown'),
                "predictor_variable_name": variable_name_lookup.get(source, source), 
                "outcome_variable_name": variable_name_lookup.get(target, target),    
                "beta": round(coef_to_report[idx], 4),
                "std_dev": round(se_b_raw[idx], 4) if not np.isnan(se_b_raw[idx]) else None,
                "p_value": max(round(p_val, 6), 1e-6) if p_val is not None and not np.isnan(p_val) else None,
                "significance": "SIGNIFICANT" if (p_val is not None and not np.isnan(p_val) and p_val < 0.05) else "NON-SIGNIFICANT",
                "beta_type": beta_type
            })

    return results

def group_regression_by_group_name(regressions):
    df = pd.DataFrame(regressions)

    # Group base columns
    df['Predictor Variable'] = df['predictor']
    df['Outcome Variable'] = df['outcome']
    df['Predictor Group Name'] = df['predictor_source']
    df['Outcome Group Name'] = df['outcome_source']
    df['Predictor Variable Name'] = df['predictor_variable_name']
    df['Outcome Variable Name'] = df['outcome_variable_name']

    # ✅ New aggregation: keep var_name + p_value for outcome vars
    def get_outcome_var_info(subdf):
        seen = {}
        for _, row in subdf.iterrows():
            var = row['Outcome Variable Name']
            if var not in seen:
                seen[var] = round(row['beta'], 4)
        return [{'var_name': var, 'beta': p} for var, p in seen.items()]


    # Custom aggregation function for p-values using Fisher's method
    def combine_p_values(p_vals):
        """Combine p-values using Fisher's method (more appropriate than mean)"""
        import numpy as np
        from scipy import stats
        
        # Remove NaN values
        p_vals = [p for p in p_vals if p is not None and not np.isnan(p)]
        
        if len(p_vals) == 0:
            return np.nan
        elif len(p_vals) == 1:
            return p_vals[0]
        else:
            # Fisher's method: -2 * sum(ln(p_i)) follows chi-square distribution
            try:
                chi2_stat = -2 * np.sum(np.log(p_vals))
                df = 2 * len(p_vals)
                combined_p = 1 - stats.chi2.cdf(chi2_stat, df)
                return combined_p
            except:
                # Fallback to minimum p-value if Fisher's method fails
                return min(p_vals)
    
    grouped = df.groupby([
        'Predictor Variable', 'Outcome Variable',
        'Predictor Group Name', 'Outcome Group Name'
    ]).agg({
        'beta': 'mean',
        'std_dev': 'mean',
        'p_value': combine_p_values,
        'Predictor Variable Name': lambda x: sorted(set(x)),
        
    }).reset_index()

    # Merge custom Outcome Variable Name info
    outcome_var_info_map = (
        df.groupby([
            'Predictor Variable', 'Outcome Variable',
            'Predictor Group Name', 'Outcome Group Name'
        ])
        .apply(get_outcome_var_info)
        .to_dict()
    )

    grouped['Outcome Variable Name'] = grouped.apply(
        lambda row: outcome_var_info_map.get((
            row['Predictor Variable'], row['Outcome Variable'],
            row['Predictor Group Name'], row['Outcome Group Name']
        ), []),
        axis=1
    )

    grouped['Significance'] = grouped['p_value'].apply(lambda p: 'SIGNIFICANT' if p < 0.05 else 'NON-SIGNIFICANT')

    # Clean final names
    grouped.rename(columns={
        'beta': 'Standardised Beta (β)',
        'std_dev': 'Std. Deviation (σ)',
        'p_value': 'p-value'
    }, inplace=True)

    group_order = ['reward', 'engagement', 'functional', 'spend']
    grouped['sort_key'] = grouped['Predictor Group Name'].apply(lambda g: group_order.index(g) if g in group_order else 99)
    grouped = grouped.sort_values(by='sort_key').drop(columns='sort_key')

    return grouped.round(4).to_dict(orient='records')


# FastAPI helper functions

def get_matched_data(survey_ids, selected_variables, use_zscore, fill_null, remove_null, use_min_max):
    """
    Get matched data from database with proper handling of raw_scores vs z_scores.
    
    Args:
        survey_ids: List of survey IDs to fetch
        selected_variables: List of variables to include
        use_zscore: If True, use z-scores; if False, use raw_scores
        fill_null: Whether to fill null values with '-'
        remove_null: Whether to remove null values
    
    Returns:
        List of records with normalized 'data' field
    """
    records = list(AdvancedRawDataRecord.find({"survey_id": {"$in": survey_ids}}))
    
    if selected_variables:
        selected_vars_set = set(v['variable'] for v in selected_variables if 'variable' in v)
        for rec in records:
            if 'raw_scores' in rec and isinstance(rec['raw_scores'], dict):
                # Filter variables and extract score from [score, brc, minmax_rt] lists
                if use_min_max:
                    rec['raw_scores'] = {k: v[2] if isinstance(v, list) and len(v) > 0 else v 
                                       for k, v in rec['raw_scores'].items() if k in selected_vars_set}
                else:
                    rec['raw_scores'] = {k: v[0] if isinstance(v, list) and len(v) > 0 else v 
                                   for k, v in rec['raw_scores'].items() if k in selected_vars_set}
            if 'z_scores' in rec and isinstance(rec['z_scores'], dict):
                rec['z_scores'] = {k: v for k, v in rec['z_scores'].items() if k in selected_vars_set}
    else:
        records = []
    
    # Always normalize the key name into 'data'
    if records:
        for rec in records:
            # CRITICAL FIX: Properly handle data field selection with fallbacks
            if use_zscore:
                # User wants z-scores
                if 'z_scores' in rec and rec['z_scores']:
                    rec['data'] = rec.pop('z_scores')
                    rec.pop('raw_scores', None)
                else:
                    # Fallback: if no z_scores, try to use existing data or raw_scores
                    if 'data' in rec and rec['data']:
                        pass
                    elif 'raw_scores' in rec and rec['raw_scores']:
                        rec['data'] = rec.pop('raw_scores')
                    else:
                        # Last resort: try to find any data field
                        for field in ['scores', 'variables', 'responses', 'values']:
                            if field in rec and rec[field]:
                                rec['data'] = rec.pop(field)
                                break
                        else:
                            rec['data'] = {}
            else:
                # User wants raw scores
                if 'raw_scores' in rec and rec['raw_scores']:
                    rec['data'] = rec.pop('raw_scores')
                    rec.pop('z_scores', None)
                else:
                    # Fallback: if no raw_scores, try to use existing data
                    if 'data' in rec and rec['data']:
                        pass
                    else:
                        # Last resort: try to find any data field
                        for field in ['scores', 'variables', 'responses', 'values']:
                            if field in rec and rec[field]:
                                rec['data'] = rec.pop(field)
                                break
                        else:
                            rec['data'] = {}

            # Handle null values for this specific record
            if fill_null:
                for key, value in rec.get("data", {}).items():
                    if value is None:
                        rec["data"][key] = '-'
            if remove_null:
                for key, value in list(rec.get("data", {}).items()):
                    if value is None:
                        rec["data"].pop(key)

    return records

def get_matched_name(survey_ids, selected_variables, use_zscore, fill_null, remove_null, use_min_max):
    """
    Get matched *label* data from database.

    This is similar to get_matched_data, but instead of returning numeric scores
    it prefers the human‑readable response value stored in AdvancedRawDataRecord.raw_scores
    (the 4th element of the [score, brc, minmax_rt, value] list), falling back to the
    numeric score if no label is available.
    
    Args:
        survey_ids: List of survey IDs to fetch
        selected_variables: List of variables to include
        use_zscore: If True, use z-scores; if False, use raw_scores
        fill_null: Whether to fill null values with '-'
        remove_null: Whether to remove null values
    
    Returns:
        List of records with normalized 'data' field
    """
    logger = logging.getLogger(__name__)
    records = list(AdvancedRawDataRecord.find({"survey_id": {"$in": survey_ids}}))
    
    if selected_variables:
        selected_vars_set = set(v['variable'] for v in selected_variables if 'variable' in v)
        for rec in records:
            if 'raw_scores' in rec and isinstance(rec['raw_scores'], dict):
                filtered = {}
                for k, v in rec['raw_scores'].items():
                    if k not in selected_vars_set:
                        continue
                    label_value = None
                    # AdvancedRawDataRecord.raw_scores values are typically
                    # [score, brc, minmax_rt, value]. For "name" lookups we
                    # prefer the 4th element (value) when present, otherwise
                    # fall back to the numeric score (index 0) or the raw value.
                    if isinstance(v, list) and v:
                        if len(v) > 3 and v[3] not in (None, ""):
                            label_value = v[3]
                        elif v[0] is not None:
                            label_value = v[0]
                    else:
                        label_value = v

                    filtered[k] = label_value

                rec['raw_scores'] = filtered

            # For "name" based data we generally do not need z_scores at all,
            # but keep the filtering consistent in case some flows still rely
            # on it as a fallback.
            if 'z_scores' in rec and isinstance(rec['z_scores'], dict):
                rec['z_scores'] = {k: v for k, v in rec['z_scores'].items() if k in selected_vars_set}
    else:
        records = []
    
    # Always normalize the key name into 'data'
    if records:
        for rec in records:
            # CRITICAL FIX: Properly handle data field selection with fallbacks
            if use_zscore:
                # User wants z-scores
                if 'z_scores' in rec and rec['z_scores']:
                    rec['data'] = rec.pop('z_scores')
                    rec.pop('raw_scores', None)
                else:
                    # Fallback: if no z_scores, try to use existing data or raw_scores
                    if 'data' in rec and rec['data']:
                        pass
                    elif 'raw_scores' in rec and rec['raw_scores']:
                        rec['data'] = rec.pop('raw_scores')
                    else:
                        # Last resort: try to find any data field
                        for field in ['scores', 'variables', 'responses', 'values']:
                            if field in rec and rec[field]:
                                rec['data'] = rec.pop(field)
                                break
                        else:
                            rec['data'] = {}
            else:
                # User wants raw scores
                if 'raw_scores' in rec and rec['raw_scores']:
                    rec['data'] = rec.pop('raw_scores')
                    rec.pop('z_scores', None)
                else:
                    # Fallback: if no raw_scores, try to use existing data
                    if 'data' in rec and rec['data']:
                        pass
                    else:
                        # Last resort: try to find any data field
                        for field in ['scores', 'variables', 'responses', 'values']:
                            if field in rec and rec[field]:
                                rec['data'] = rec.pop(field)
                                break
                        else:
                            rec['data'] = {}

            # Handle null values for this specific record
            if fill_null:
                for key, value in rec.get("data", {}).items():
                    if value is None:
                        rec["data"][key] = '-'
            if remove_null:
                for key, value in list(rec.get("data", {}).items()):
                    if value is None:
                        rec["data"].pop(key)

    return records


def compute_ranking_data(survey_ids, selected_variables, participant_ids=None, breakout_name=None, sample_size=None):
    """
    Compute counts of unique values for each selected variable across matching records.

    Args:
        survey_ids: Comma-separated string or list of survey IDs
        selected_variables: List of variable descriptors (expects items with key 'variable')
        participant_ids: Optional list of participant IDs to filter on

    Returns:
        Dict[str, Dict[Any, int]] mapping variable -> {value -> count}
    """
    logger = logging.getLogger(__name__)

    # Build query
    if breakout_name == "All Sample":
        query = {"survey_id": {"$in": survey_ids or []}}
    else:
        query = {"survey_id": {"$in": survey_ids or []}, "participant_id": {"$in": participant_ids}}

    records = list(AdvancedRawDataRecord.find(query))

    # Prepare selected variable set
    selected_vars_set = set()
    if selected_variables:
        selected_vars_set = set(v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable'))

    # Early return if nothing to count
    if not selected_vars_set or not records:
        sample_count = len(records or [])
        return {"counts": {}, "percentages": {}, "denominator": sample_count, "weighted_totals": {}, "data": [], "sample_size": sample_count}

    # Count unique values per variable
    counts_by_variable = {}
    for var in selected_vars_set:
        counts_by_variable[var] = {}

    for rec in records:
        raw_scores = rec.get('raw_scores')
        if not isinstance(raw_scores, dict):
            continue
        for var in selected_vars_set:
            if var not in raw_scores:
                continue
            value = raw_scores.get(var)
            # If the value is a list like [score, brc, minmax_rt], take the score at index 0
            if isinstance(value, list) and len(value) > 0:
                value = value[0]
            # Exclude nulls and zeros
            if value is None:
                continue
            if isinstance(value, (int, float)) and value == 0:
                continue
            # Count
            var_counts = counts_by_variable[var]
            var_counts[value] = var_counts.get(value, 0) + 1

    # Compute percentages using denominator = len(records) based on UNWEIGHTED counts
    denominator = len(records or [])
    percentages_by_variable = {}
    for var, value_counts in counts_by_variable.items():
        var_percentages = {}
        if denominator > 0:
            for value, count in value_counts.items():
                var_percentages[value] = (count / denominator) * 100.0
        else:
            for value in value_counts.keys():
                var_percentages[value] = 0.0
        percentages_by_variable[var] = var_percentages

    weighted_counts_by_variable = {}
    for var, value_counts in counts_by_variable.items():
        # Build a flexible weight map per variable based on observed unique numeric values
        # Smallest value gets highest weight (n), largest gets weight 1
        numeric_unique_sorted = sorted({int(v) for v in value_counts.keys() if isinstance(v, (int, float)) and float(v).is_integer()})
        n_unique = len(numeric_unique_sorted)
        var_weight_map = {val: (n_unique - idx) for idx, val in enumerate(numeric_unique_sorted)} if n_unique > 0 else {}

        weighted_counts = {}
        for value, count in value_counts.items():
            if isinstance(value, (int, float)) and float(value) == int(value) and int(value) in var_weight_map:
                weight = var_weight_map[int(value)]
            else:
                weight = 1
            weighted_counts[value] = count * weight
        # Compute and embed total for this variable
        total_weighted = sum(weighted_counts.values())
        weighted_counts['total'] = total_weighted
        weighted_counts_by_variable[var] = weighted_counts

    # Compute total of weighted counts per variable
    weighted_totals = {var: (value_counts.get('total') if isinstance(value_counts, dict) else 0) for var, value_counts in weighted_counts_by_variable.items()}

    # Build combined data array, preserve the order from selected_variables if provided
    ordered_vars = [v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable')] if selected_variables else list(weighted_counts_by_variable.keys())
    data = []
    for var in ordered_vars:
        counts_obj = weighted_counts_by_variable.get(var, {})
        perc_obj = dict(percentages_by_variable.get(var, {}))
        # Add total for percentage (sum of percentage values)
        if perc_obj:
            try:
                perc_total = sum(v for k, v in perc_obj.items() if isinstance(v, (int, float)))
            except Exception:
                perc_total = 0.0
            perc_obj['total'] = perc_total
        data.append({
            "variable": var,
            "count": counts_obj,
            "percentage": perc_obj
        })

    return {"results": data, "base": denominator}

def compute_demotable_data(survey_ids, selected_variables, participant_ids=None, breakout_name=None, sample_size=None):
    """
    Compute counts of unique values for each selected variable across matching records.

    Args:
        survey_ids: Comma-separated string or list of survey IDs
        selected_variables: List of variable descriptors (expects items with key 'variable')
        participant_ids: Optional list of participant IDs to filter on

    Returns:
        Dict[str, Dict[Any, int]] mapping variable -> {value -> count}
    """
    logger = logging.getLogger(__name__)

    # Build query
    if breakout_name == "All Sample":
        query = {"survey_id": {"$in": survey_ids or []}}
    else:
        query = {"survey_id": {"$in": survey_ids or []}, "participant_id": {"$in": participant_ids}}

    records = list(AdvancedRawDataRecord.find(query))

    # Prepare selected variable set
    selected_vars_set = set()
    if selected_variables:
        selected_vars_set = set(v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable'))

    # Early return if nothing to count
    if not selected_vars_set or not records:
        sample_count = len(records or [])
        return {"counts": {}, "percentages": {}, "denominator": sample_count, "simple_totals": {}, "data": [], "sample_size": sample_count}

    # Count unique values per variable, using actual_value as key and storing label info
    counts_by_variable = {}
    labels_by_variable = {}  # Track labels for each actual_value
    for var in selected_vars_set:
        counts_by_variable[var] = {}
        labels_by_variable[var] = {}

    for rec in records:
        raw_scores = rec.get('raw_scores')
        if not isinstance(raw_scores, dict):
            continue
        for var in selected_vars_set:
            if var not in raw_scores:
                continue
            value = raw_scores.get(var)
            # If the value is a list like [score, brc, minmax_rt], take the score at index 0
            if isinstance(value, list) and len(value) > 0:
                actual_value = value[0]
                label = value[3] if len(value) > 3 else value[0]
            else:
                actual_value = value
                label = value
            
            # Convert label to string if it's not hashable (e.g., dict, list)
            if isinstance(label, dict):
                if label == {}:  # If label is empty dict, use the actual value
                    label = actual_value
                else:
                    label = str(label)
            elif isinstance(label, list):
                label = str(label)
            elif label is None:
                label = "None"
            # Normalize boolean-like labels: map True/"true" to 1
            if label is True:
                label = 1
            elif isinstance(label, str) and label.strip().lower() == "true":
                label = 1
            
            # Exclude nulls and zeros
            if actual_value is None:
                continue
            if isinstance(actual_value, (int, float)) and actual_value == 0:
                continue
            # Count using actual_value as key and store label info
            var_counts = counts_by_variable[var]
            var_labels = labels_by_variable[var]
            var_counts[actual_value] = var_counts.get(actual_value, 0) + 1
            var_labels[actual_value] = label  # Store the label for this actual_value

    # Compute percentages using denominator = len(records) based on UNWEIGHTED counts
    denominator = len(records or [])
    percentages_by_variable = {}
    for var, value_counts in counts_by_variable.items():
        var_percentages = {}
        if denominator > 0:
            for actual_value, count in value_counts.items():
                var_percentages[actual_value] = (count / denominator) * 100.0
        else:
            for actual_value in value_counts.keys():
                var_percentages[actual_value] = 0.0
        percentages_by_variable[var] = var_percentages

    # Use simple counts without weighting
    simple_counts_by_variable = {}
    for var, value_counts in counts_by_variable.items():
        simple_counts = dict(value_counts)
        # Compute and embed total for this variable
        total_simple = sum(simple_counts.values())
        simple_counts['total'] = total_simple
        simple_counts_by_variable[var] = simple_counts

    # Compute total of simple counts per variable
    simple_totals = {var: (value_counts.get('total') if isinstance(value_counts, dict) else 0) for var, value_counts in simple_counts_by_variable.items()}

    # Build combined data array, preserve the order from selected_variables if provided
    ordered_vars = [v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable')] if selected_variables else list(simple_counts_by_variable.keys())
    data = []
    for var in ordered_vars:
        counts_obj = simple_counts_by_variable.get(var, {})
        perc_obj = dict(percentages_by_variable.get(var, {}))
        
        # Restructure to actual_value: [label, count] and actual_value: [label, percentage] format
        restructured_counts = {}
        restructured_percentages = {}
        
        # Get the labels mapping for this variable
        var_labels = labels_by_variable.get(var, {})
        
        for actual_value, count in counts_obj.items():
            if actual_value != 'total':  # Skip total for now
                # Use actual_value as key, with [label, count] as the value
                label = var_labels.get(actual_value, actual_value)
                restructured_counts[actual_value] = [label, count]
        
        for actual_value, percentage in perc_obj.items():
            if actual_value != 'total':  # Skip total for now
                # Use actual_value as key, with [label, percentage] as the value
                label = var_labels.get(actual_value, actual_value)
                restructured_percentages[actual_value] = [label, percentage]
        
        # Add total back if it exists
        if 'total' in counts_obj:
            restructured_counts['total'] = ['total', counts_obj['total']]
        if 'total' in perc_obj:
            restructured_percentages['total'] = ['total', perc_obj['total']]
        
        data.append({
            "variable": var,
            "count": restructured_counts,
            "percentage": restructured_percentages
        })

    return {"results": data, "base": denominator}

def compute_pairwise_data(survey_ids, selected_variables, participant_ids=None, breakout_name=None, sample_size=None):
    """
    Compute counts of unique values for each selected variable across matching records.

    Args:
        survey_ids: Comma-separated string or list of survey IDs
        selected_variables: List of variable descriptors (expects items with key 'variable')
        participant_ids: Optional list of participant IDs to filter on

    Returns:
        Dict[str, Dict[Any, int]] mapping variable -> {value -> count}
    """
    logger = logging.getLogger(__name__)

    # Build query
    if breakout_name == "All Sample":
        query = {"survey_id": {"$in": survey_ids or []}}
    else:
        query = {"survey_id": {"$in": survey_ids or []}, "participant_id": {"$in": participant_ids}}

    records = list(AdvancedRawDataRecord.find(query))

    # Prepare selected variable set
    selected_vars_set = set()
    if selected_variables:
        selected_vars_set = set(v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable'))

    # Early return if nothing to process
    if not selected_vars_set or not records:
        sample_count = len(records or [])
        return {"results": [], "base": sample_count}

    # Collect transformed values per variable for average calculation
    values_by_variable = {}
    for var in selected_vars_set:
        values_by_variable[var] = []

    for rec in records:
        raw_scores = rec.get('raw_scores')
        if not isinstance(raw_scores, dict):
            continue
        for var in selected_vars_set:
            if var not in raw_scores:
                continue
            value = raw_scores.get(var)
            # If the value is a list like [score, brc, minmax_rt], take the score at index 0
            if isinstance(value, list) and len(value) > 0:
                candidate = value[0]
                # Convert dash '-' to 0, try numeric cast otherwise
                if isinstance(candidate, str) and candidate.strip() == "-":
                    value = 0
                else:
                    try:
                        value = float(candidate)
                    except Exception:
                        value = None
            elif isinstance(value, str):
                # Convert dash '-' to 0, else try numeric cast
                if value.strip() == "-":
                    value = 0
                else:
                    try:
                        value = float(value)
                    except Exception:
                        value = None
            # Exclude nulls (must not include in count/average computation)
            if value is None:
                continue
            # Transform raw_scores by dividing by 9 and multiplying by 100
            if isinstance(value, (int, float)) and value != 0:
                transformed_value = (value / 9) * 100
                # Exclude transformed values that equal 0 (must not include in count/average computation)
                values_by_variable[var].append(transformed_value)

    # Compute averages for each variable
    averages_by_variable = {}
    for var, values in values_by_variable.items():
        if values:
            average = sum(values) / len(values)
            averages_by_variable[var] = {
                'average': average,
                'count': len(values)
            }
        else:
            averages_by_variable[var] = {
                'average': 0.0,
                'count': 0
            }

    # Build combined data array, preserve the order from selected_variables if provided
    ordered_vars = [v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable')] if selected_variables else list(averages_by_variable.keys())
    data = []
    for var in ordered_vars:
        avg_data = averages_by_variable.get(var, {'average': 0.0, 'count': 0})
        data.append({
            "variable": var,
            "average": avg_data['average'],
            "count": avg_data['count']
        })

    return {"results": data, "base": len(records or [])}

def compute_pairwise_data_v2(survey_ids, selected_variables, participant_ids=None, breakout_name=None, sample_size=None):
    """
    Compute regression analysis for each selected variable across matching records using original values.

    Args:
        survey_ids: Comma-separated string or list of survey IDs
        selected_variables: List of variable descriptors (expects items with key 'variable')
        participant_ids: Optional list of participant IDs to filter on

    Returns:
        Dict with regression results for each variable
    """
    import numpy as np
    from scipy import stats
    
    logger = logging.getLogger(__name__)

    # Build query
    if breakout_name == "All Sample":
        query = {"survey_id": {"$in": survey_ids or []}}
    else:
        query = {"survey_id": {"$in": survey_ids or []}, "participant_id": {"$in": participant_ids}}

    records = list(AdvancedRawDataRecord.find(query))

    # Prepare selected variable set
    selected_vars_set = set()
    if selected_variables:
        selected_vars_set = set(v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable'))

    # Early return if nothing to process
    if not selected_vars_set or not records:
        sample_count = len(records or [])
        return {"results": [], "base": sample_count}

    # Collect original values per variable for regression calculation
    values_by_variable = {}
    for var in selected_vars_set:
        values_by_variable[var] = []

    for rec in records:
        raw_scores = rec.get('raw_scores')
        if not isinstance(raw_scores, dict):
            continue
        for var in selected_vars_set:
            if var not in raw_scores:
                continue
            value = raw_scores.get(var)
            # If the value is a list like [score, brc, minmax_rt], take the score at index 0
            if isinstance(value, list) and len(value) > 0:
                candidate = value[0]
                # Convert dash '-' to 0, keep original value otherwise
                if isinstance(candidate, str) and candidate.strip() == "-":
                    value = 0
                else:
                    try:
                        value = float(candidate)
                    except Exception:
                        value = None
            elif isinstance(value, str):
                # Convert dash '-' to 0, keep original value otherwise
                if value.strip() == "-":
                    value = 0
                else:
                    try:
                        value = float(value)
                    except Exception:
                        value = None
            # Include all values (including 0) for regression
            if value is not None:
                values_by_variable[var].append(value)

    # Compute regression for each variable
    regression_by_variable = {}
    for var, values in values_by_variable.items():
        if len(values) > 1:
            # Create x values (indices) and y values (the actual data)
            x = np.arange(len(values))
            y = np.array(values)
            
            # Perform linear regression
            slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)
            
            regression_by_variable[var] = {
                'slope': slope,
                'intercept': intercept,
                'r_squared': r_value ** 2,
                'p_value': p_value,
                'std_error': std_err,
                'count': len(values)
            }
        else:
            regression_by_variable[var] = {
                'slope': 0.0,
                'intercept': values[0] if values else 0.0,
                'r_squared': 0.0,
                'p_value': 1.0,
                'std_error': 0.0,
                'count': len(values)
            }

    # Build combined data array, preserve the order from selected_variables if provided
    ordered_vars = [v.get('variable') for v in selected_variables if isinstance(v, dict) and v.get('variable')] if selected_variables else list(regression_by_variable.keys())
    data = []
    for var in ordered_vars:
        reg_data = regression_by_variable.get(var, {
            'slope': 0.0, 'count': 0
        })
        data.append({
            "variable": var,
            "average": reg_data['slope'],
            "count": reg_data['count']
        })

    return {"results": data, "base": len(records or [])}


def compute_average_data(survey_ids, selected_variables, pairwise_computation, n_statements, participant_ids=None, breakout_name=None, sample_size=None, increase_percent=None):
    """
    Compute averages for each selected variable across matching records using original values (no transformation).

    - Dashes ('-') are converted to 0
    - Non-numeric values are ignored
    - Values equal to 0 are excluded from the average, matching the original behavior
    """
    logger = logging.getLogger(__name__)


    # Build query
    # Ensure survey_ids and participant_ids are arrays
    survey_ids_array = survey_ids if isinstance(survey_ids, list) else (survey_ids or [])
    participant_ids_array = participant_ids if isinstance(participant_ids, list) else (participant_ids or [])
    logger.info(f"survey_ids_array: {survey_ids_array}")
    logger.info(f"participant_ids_array: {participant_ids_array}")
    logger.info(f"breakout_name: {breakout_name}")
    if breakout_name == "All Sample":
        query = {"survey_id": {"$in": survey_ids_array}}
    else:
        query = {"survey_id": {"$in": survey_ids_array}, "participant_id": {"$in": participant_ids_array}}

    try:
        records = list(AdvancedRawDataRecord.find(query))
    except Exception as e:
        logger.error(f"Database connection error: {e}")
        return {"results": [], "base": 0, "error": f"Database connection failed: {str(e)}"}

    # Prepare variable set using selected_variables for both computation types
    selected_vars_set = set()
    if selected_variables:
        selected_vars_set = set(
            v.get('variable') for v in selected_variables
            if isinstance(v, dict) and v.get('variable')
        )

    # Early return if nothing to process
    if not selected_vars_set or not records:
        sample_count = len(records or [])
        logger.warning(f"Early return: selected_vars_set={len(selected_vars_set) if selected_vars_set else 0}, records={len(records) if records else 0}")
        return {"results": [], "base": sample_count}

    # Collect data based on computation type
    if pairwise_computation:
        # For pairwise computation, collect data grouped by statement number per respondent
        # respondent_statements = {respondent_id: {statement_num: [transformed_rt_values]}}
        logger.info(f"Starting pairwise computation with {len(selected_vars_set)} variables and {len(records)} records")
        respondent_statements = {}
        
        for rec in records:
            raw_scores = rec.get('raw_scores')
            if not isinstance(raw_scores, dict):
                continue
            
            participant_id = rec.get('participant_id', 'unknown')
            
            # Initialize respondent data if not exists
            if participant_id not in respondent_statements:
                respondent_statements[participant_id] = {}
            
            for var in selected_vars_set:
                if var not in raw_scores:
                    continue
                
                value = raw_scores.get(var)
                if isinstance(value, list) and len(value) >= 5:
                    # Extract score (index 0) and rt (index 4)
                    score = value[0]
                    rt = value[4]
                    
                    # Convert score to appropriate format
                    if isinstance(score, str) and score.strip() == "-":
                        score = 0
                    else:
                        try:
                            score = float(score) if score is not None else 0
                        except Exception:
                            score = 0
                    
                    # Convert rt to appropriate format
                    if isinstance(rt, str) and rt.strip() == "-":
                        rt = 0
                    else:
                        try:
                            rt = float(rt) if rt is not None else 0
                        except Exception:
                            rt = 0
                    
                    # Group transformed_rt by statement number (score corresponds to statement number)
                    # Only process if we have valid score and rt values
                    if score > 0 and rt > 0 and n_statements and score <= n_statements:
                        statement_num = int(score)  # score corresponds to statement number
                        
                        if statement_num not in respondent_statements[participant_id]:
                            respondent_statements[participant_id][statement_num] = []
                        
                        # Transform rt using formula: 100000 / rt
                        transformed_rt = 100000 / rt
                        respondent_statements[participant_id][statement_num].append(transformed_rt)
        
        logger.info(f"Processed {len(respondent_statements)} respondents with data")
        
        # Convert to values_by_variable format for compatibility
        values_by_variable = {}
        for var in selected_vars_set:
            values_by_variable[var] = []
            # For pairwise computation, we'll use the compiled rt data
            # This will be processed differently in the averaging section
        
    else:
        # Regular computation - collect original values per variable for average calculation
        values_by_variable = {}
        for var in selected_vars_set:
            values_by_variable[var] = []

        for rec in records:
            raw_scores = rec.get('raw_scores')
            if not isinstance(raw_scores, dict):
                continue
            for var in selected_vars_set:
                if var not in raw_scores:
                    continue
                value = raw_scores.get(var)
                # If the value is a list like [score, brc, minmax_rt], take the score at index 0
                if isinstance(value, list) and len(value) > 0:
                    candidate = value[0]
                    if isinstance(candidate, str) and candidate.strip() == "-":
                        value = 0
                    else:
                        try:
                            value = float(candidate)
                        except Exception:
                            value = None
                elif isinstance(value, str):
                    if value.strip() == "-":
                        value = 0
                    else:
                        try:
                            value = float(value)
                        except Exception:
                            value = None
                # Convert nulls to 0 and include in average/count
                if value is None:
                    value = 0
                # Use the original numeric value without transformation
                values_by_variable[var].append(value)

    # Compute averages for each variable
    averages_by_variable = {}
    
    if pairwise_computation:
        # For pairwise computation, calculate percentages per respondent per statement
        if n_statements and n_statements > 0:
            # Create sequence from 1 to n_statements
            statement_sequence = list(range(1, n_statements + 1))
            
            # Process each respondent individually
            for participant_id, statements_data in respondent_statements.items():
                # Calculate statement sums for this respondent
                statement_sums = {}
                
                for statement_num in statement_sequence:
                    if statement_num in statements_data and statements_data[statement_num]:
                        # Sum all transformed_rt values for this statement
                        statement_sums[statement_num] = sum(statements_data[statement_num])
                    else:
                        statement_sums[statement_num] = 0
                
                # Find the maximum sum across all statements for this respondent
                max_sum = max(statement_sums.values()) if statement_sums.values() else 1
                
                # Calculate percentages for each statement
                respondent_percentages = {}
                for statement_num in statement_sequence:
                    if max_sum > 0:
                        percentage = (statement_sums[statement_num] / max_sum) * 100
                    else:
                        percentage = 0
                    respondent_percentages[f"statement_{statement_num}"] = round(percentage, 2)
                
                # Store the result for this respondent
                var_name = f"respondent_{participant_id}_percentages"
                averages_by_variable[var_name] = {
                    'respondent_id': participant_id,
                    'percentages': respondent_percentages,
                    'statement_sums': statement_sums,
                    'max_sum': max_sum,
                    'raw_data': statements_data
                }
            
            # Also create a summary with all respondents' data
            all_respondent_data = {}
            for participant_id, statements_data in respondent_statements.items():
                all_respondent_data[participant_id] = {
                    'statements': statements_data,
                    'percentages': averages_by_variable.get(f"respondent_{participant_id}_percentages", {}).get('percentages', {})
                }
            
            averages_by_variable['all_respondents'] = {
                'respondent_data': all_respondent_data,
                'n_statements': n_statements,
                'total_respondents': len(respondent_statements)
            }
            
            # Calculate average percentage per statement across all respondents
            statement_averages = {}
            for statement_num in statement_sequence:
                statement_percentages = []
                
                # Collect all percentages for this statement from all respondents
                for participant_id, statements_data in respondent_statements.items():
                    respondent_key = f"respondent_{participant_id}_percentages"
                    if respondent_key in averages_by_variable:
                        percentages = averages_by_variable[respondent_key]['percentages']
                        statement_key = f"statement_{statement_num}"
                        if statement_key in percentages:
                            statement_percentages.append(percentages[statement_key])
                
                # Calculate average percentage for this statement
                if statement_percentages:
                    avg_percentage = sum(statement_percentages) / len(statement_percentages)
                else:
                    avg_percentage = 0.0
                
                # Apply increase_percent if provided (convert from percentage to decimal)
                if increase_percent is not None and increase_percent != 0:
                    avg_percentage = avg_percentage * (1 + (increase_percent / 100))
                
                # Store in the format expected by the results generation section
                var_name = f"Statement {statement_num}"
                averages_by_variable[var_name] = {
                    'average': round(avg_percentage, 2),
                    'count': len(statement_percentages)
                }
    
    else:
        # Regular computation
        for var, values in values_by_variable.items():
            if values:
                average = sum(values) / len(values)
                # Apply increase_percent if provided (convert from percentage to decimal)
                if increase_percent is not None and increase_percent != 0:
                    average = average * (1 + (increase_percent / 100))
                averages_by_variable[var] = {
                    'average': average,
                    'count': len(values)
                }
            else:
                averages_by_variable[var] = {
                    'average': 0.0,
                    'count': 0
                }

    # Build combined data array, preserve the order based on computation type
    if pairwise_computation:
        # For pairwise computation, order by statement numbers
        ordered_vars = []
        
        if n_statements and n_statements > 0:
            # Order by statement number
            for statement_num in range(1, n_statements + 1):
                var_name = f"Statement {statement_num}"
                if var_name in averages_by_variable:
                    ordered_vars.append(var_name)
            
            # Add overall average at the end
            if 'overall_average' in averages_by_variable:
                ordered_vars.append('overall_average')
    else:
        # Regular computation - preserve the order from selected_variables if provided
        ordered_vars = [
            v.get('variable') for v in selected_variables
            if isinstance(v, dict) and v.get('variable')
        ] if selected_variables else list(averages_by_variable.keys())

    data = []
    if pairwise_computation:
        # For pairwise computation, create simplified results with statement number as variable
        logger.info(f"Creating results: n_statements={n_statements}, averages_by_variable keys={list(averages_by_variable.keys())}")
        if n_statements and n_statements > 0:
            for statement_num in range(1, n_statements + 1):
                var_name = f"Statement {statement_num}"
                avg_data = averages_by_variable.get(var_name, {'average': 0.0, 'count': 0})
                
                result_item = {
                    "variable": var_name,  # Use statement number as variable
                    "average": avg_data['average'],
                    "count": avg_data['count']
                }
                data.append(result_item)
                logger.info(f"Added result for statement_{statement_num}: average={avg_data['average']}, count={avg_data['count']}")
    else:
        # Regular computation
        for var in ordered_vars:
            avg_data = averages_by_variable.get(var, {'average': 0.0, 'count': 0})
            result_item = {
                "variable": var,
                "average": avg_data['average'],
                "count": avg_data['count']
            }
            data.append(result_item)

    return {"results": data, "base": len(records or [])}


def get_matched_ranking_data(survey_ids, selected_variables, filter_breakout_ids=None):
    """
    Get unique values and their counts for each variable in ranking analysis, optionally filtered by combined filter and breakout IDs.
    
    Args:
        survey_ids: List of survey IDs to fetch
        selected_variables: List of variables to include
        filter_breakout_ids: List of combined filter and breakout IDs to apply (optional)
    
    Returns:
        Dictionary with variable names as keys and value counts as values, optionally segmented by filters/breakouts
    """
    logger = logging.getLogger(__name__)
    print("=== DEBUG: get_matched_ranking_data function called ===")  # Fallback print
    logger.info("=== get_matched_ranking_data function called ===")
    logger.info(f"get_matched_ranking_data - survey_ids: {survey_ids}")
    logger.info(f"get_matched_ranking_data - selected_variables count: {len(selected_variables) if selected_variables else 0}")
    # Safe preview logging for potentially large structures
    def _preview(obj):
        try:
            if isinstance(obj, list):
                sample = obj[:1]
            else:
                sample = obj
            return json.dumps(sample, default=str)[:1000]
        except Exception:
            return str(type(obj))
    try:
        logger.info(f"get_matched_ranking_data - filter_breakout_ids count: {len(filter_breakout_ids) if filter_breakout_ids else 0}")
        if filter_breakout_ids:
            logger.info(f"get_matched_ranking_data - filter_breakout_ids preview: {_preview(filter_breakout_ids)}")
    except Exception:
        logger.info("get_matched_ranking_data - filter_breakout_ids logging failed")
    
    # Get base records from database - use AdvancedRawDataRecord
    logger.info(f"get_matched_ranking_data - Querying AdvancedRawDataRecord for survey_ids: {survey_ids}")
    records = list(AdvancedRawDataRecord.find({"survey_id": {"$in": survey_ids}}))
    logger.info(f"get_matched_ranking_data - found {len(records)} records from AdvancedRawDataRecord")
    try:
        # Sanitize and preview first couple records with key fields
        def _sanitize_record(doc):
            try:
                if not isinstance(doc, dict):
                    return str(doc)
                cleaned = {
                    "_id": str(doc.get("_id")),
                    "participant_id": doc.get("participant_id"),
                    "survey_id": doc.get("survey_id"),
                }
                # Include a small subset of raw_scores keys for visibility
                rs = doc.get("raw_scores")
                if isinstance(rs, dict):
                    sample_keys = list(rs.keys())[:10]
                    cleaned["raw_scores_keys"] = sample_keys
                    # Also include first 3 key->value(score) pairs (only the score index 0 if list)
                    sample_pairs = {}
                    for k in sample_keys[:3]:
                        v = rs.get(k)
                        if isinstance(v, list) and v:
                            sample_pairs[k] = v[0]
                        else:
                            sample_pairs[k] = v
                    cleaned["raw_scores_sample"] = sample_pairs
                zs = doc.get("z_scores")
                if isinstance(zs, dict):
                    cleaned["z_scores_keys"] = list(zs.keys())[:10]
                return cleaned
            except Exception as e:
                return {"error": f"sanitize_failed: {type(e).__name__}"}

        preview = [_sanitize_record(r) for r in records[:2]]
        logger.info(f"get_matched_ranking_data - records preview JSON: {json.dumps(preview, default=str)[:2000]}")
        # Log participant_id coverage info
        pid_set = {str(r.get('participant_id')) for r in records if r.get('participant_id')}
        sample_pids = list(pid_set)[:10]
        logger.info(f"get_matched_ranking_data - unique participant_ids: {len(pid_set)}, sample: {sample_pids}")
    except Exception as e:
        logger.info(f"get_matched_ranking_data - records preview logging failed: {e}")
    
    # Check if any records exist at all in the collection
    try:
        collection = AdvancedRawDataRecord.get_collection()
        logger.info(f"get_matched_ranking_data - Collection name: {collection.name}")
        total_records = collection.count_documents({})
        logger.info(f"get_matched_ranking_data - Total records in AdvancedRawDataRecord collection: {total_records}")
    except Exception as e:
        logger.error(f"get_matched_ranking_data - Error accessing collection: {e}")
        return []
    
    # Check if any records exist for any survey_id
    if total_records > 0:
        sample_records = list(AdvancedRawDataRecord.find({}).limit(5))
        sample_survey_ids = [r.get('survey_id') for r in sample_records if r.get('survey_id')]
        logger.info(f"get_matched_ranking_data - Sample survey_ids in AdvancedRawDataRecord: {sample_survey_ids}")
        
        # Check specifically for survey_id 692
        records_692 = list(AdvancedRawDataRecord.find({"survey_id": 692}))
        logger.info(f"get_matched_ranking_data - Records specifically for survey_id 692 in AdvancedRawDataRecord: {len(records_692)}")
        
        if records_692:
            sample_692 = records_692[0]
            logger.info(f"get_matched_ranking_data - Sample record for 692 keys: {list(sample_692.keys())}")
            if 'raw_scores' in sample_692:
                raw_scores = sample_692['raw_scores']
                logger.info(f"get_matched_ranking_data - raw_scores type: {type(raw_scores)}")
                if isinstance(raw_scores, dict):
                    logger.info(f"get_matched_ranking_data - raw_scores keys count: {len(raw_scores)}")
                    sample_keys = list(raw_scores.keys())[:5]
                    logger.info(f"get_matched_ranking_data - Sample raw_scores keys: {sample_keys}")
    
  
    if not records:
        logger.warning("get_matched_ranking_data - No records found in AdvancedRawDataRecord for the requested survey_ids")
        logger.info("get_matched_ranking_data - Checking if data needs to be computed or if it exists in other collections...")
        
        # Check if we need to compute the data first
        logger.info("get_matched_ranking_data - AdvancedRawDataRecord is empty. Data may need to be computed first.")
        logger.info("get_matched_ranking_data - To populate data, you may need to run the compute_raw_data task for survey_id 692")
        
        # Check if data exists in other collections for reference
        try:
            from app.db.mongo import RawScoreRecord
            raw_total = RawScoreRecord.get_collection().count_documents({})
            if raw_total > 0:
                raw_sample = list(RawScoreRecord.find({}).limit(3))
                raw_project_ids = [r.get('project_id') for r in raw_sample if r.get('project_id')]
                logger.info(f"get_matched_ranking_data - RawScoreRecord has {raw_total} records with project_ids: {raw_project_ids}")
                logger.info("get_matched_ranking_data - Note: RawScoreRecord uses project_id, not survey_id")
        except Exception as e:
            logger.error(f"get_matched_ranking_data - Error checking RawScoreRecord: {e}")
        
        return []
    
    # Debug: Show sample record structure
    if records:
        sample_record = records[0]
        logger.info(f"get_matched_ranking_data - sample record keys: {list(sample_record.keys())}")
        if 'raw_scores' in sample_record:
            raw_scores = sample_record['raw_scores']
            logger.info(f"get_matched_ranking_data - raw_scores type: {type(raw_scores)}")
            if isinstance(raw_scores, dict) and raw_scores:
                logger.info(f"get_matched_ranking_data - raw_scores keys count: {len(raw_scores)}")
                sample_key = list(raw_scores.keys())[0]
                sample_value = raw_scores[sample_key]
                logger.info(f"get_matched_ranking_data - sample raw_score for '{sample_key}': {sample_value} (type: {type(sample_value)})")
                if isinstance(sample_value, list) and sample_value:
                    logger.info(f"get_matched_ranking_data - sample value is list with {len(sample_value)} elements: {sample_value}")
    
    # Process selected variables
    if not selected_variables:
        logger.warning("get_matched_ranking_data - No selected_variables provided")
        return []
    
    selected_vars_set = set(v['variable'] for v in selected_variables if 'variable' in v)
    logger.info(f"get_matched_ranking_data - selected_vars_set: {list(selected_vars_set)[:5]}...")  # Show first 5
    
    # Process combined filter and breakout IDs
    filtered_participant_ids = None
    breakout_groups = None
    filter_objects = []
    breakout_objects = []
    
    if filter_breakout_ids:
        logger.info(f"get_matched_ranking_data - processing {len(filter_breakout_ids)} filter/breakout objects")
        
        # Separate filters and breakouts based on type field
        for obj in filter_breakout_ids:
            if isinstance(obj, dict):
                obj_type = obj.get('type', 'unknown')
                if obj_type == 'filter':
                    filter_objects.append(obj)
                elif obj_type == 'breakout':
                    breakout_objects.append(obj)
                else:
                    # If no type specified, try to determine based on structure
                    if 'participant_ids' in obj:
                        # Default to filter if no type specified
                        filter_objects.append(obj)
                        logger.info(f"get_matched_ranking_data - Treating object '{obj.get('name', 'Unknown')}' as filter (no type specified)")
        
        # Process filters
        if filter_objects:
            logger.info(f"get_matched_ranking_data - applying {len(filter_objects)} filters")
            # Intersect participants across all filters (AND logic)
            filtered_participant_ids = None
            for filter_obj in filter_objects:
                if 'participant_ids' in filter_obj:
                    participant_ids_field = filter_obj['participant_ids']
                    participant_ids_set = set()
                    if isinstance(participant_ids_field, str) and participant_ids_field:
                        participant_ids_set = set(pid.strip() for pid in participant_ids_field.split(',') if pid.strip())
                    elif isinstance(participant_ids_field, list) and participant_ids_field:
                        participant_ids_set = set(str(pid).strip() for pid in participant_ids_field if str(pid).strip())
                    logger.info(
                        f"get_matched_ranking_data - Filter '{filter_obj.get('name', 'Unknown')}' has {len(participant_ids_set)} participants"
                    )
                    if filtered_participant_ids is None:
                        filtered_participant_ids = participant_ids_set
                    else:
                        filtered_participant_ids &= participant_ids_set
            
            if filtered_participant_ids:
                logger.info(
                    f"get_matched_ranking_data - Total filtered participants after intersection: {len(filtered_participant_ids)}"
                )
            else:
                logger.warning("get_matched_ranking_data - No participant IDs found in filters")
        
        # Process breakouts
        if breakout_objects:
            logger.info(f"get_matched_ranking_data - applying {len(breakout_objects)} breakouts")
            breakout_groups = {}
            for breakout_obj in breakout_objects:
                if 'participant_ids' in breakout_obj:
                    breakout_name = breakout_obj.get('name', 'Unknown')
                    participant_ids_field = breakout_obj['participant_ids']
                    group_set = set()
                    if isinstance(participant_ids_field, str) and participant_ids_field:
                        group_set = set(pid.strip() for pid in participant_ids_field.split(',') if pid.strip())
                    elif isinstance(participant_ids_field, list) and participant_ids_field:
                        group_set = set(str(pid).strip() for pid in participant_ids_field if str(pid).strip())
                    if group_set:
                        breakout_groups[breakout_name] = group_set
                        logger.info(f"get_matched_ranking_data - Breakout '{breakout_name}' has {len(group_set)} participants")
            
            if breakout_groups:
                logger.info(f"get_matched_ranking_data - Total breakout groups: {len(breakout_groups)}")
            else:
                logger.warning("get_matched_ranking_data - No participant IDs found in breakouts")
    
    # Initialize counters for each variable
    variable_value_counts = {}
    for var_name in selected_vars_set:
        variable_value_counts[var_name] = {}
    
    # Process each record to collect unique values and counts
    records_processed = 0
    for rec in records:
        participant_id = rec.get('participant_id')
        if not participant_id:
            continue
        
        # Apply filters if provided
        if filtered_participant_ids and str(participant_id) not in filtered_participant_ids:
            continue  # Skip this record if it doesn't match the filter
            
        records_processed += 1
        
        # Process raw_scores only - AdvancedRawDataRecord has raw_scores as a dictionary with [score, brc, minmax_rt, value] lists
        if 'raw_scores' in rec and isinstance(rec['raw_scores'], dict):
            for var_name, var_value in rec['raw_scores'].items():
                if var_name in selected_vars_set:
                    # Handle list format [score, brc, minmax_rt, value]
                    if isinstance(var_value, list) and len(var_value) > 0:
                        # For ranking, we typically want the score (first element)
                        actual_value = var_value[0]
                    else:
                        actual_value = var_value
                    
                    # Count this value
                    if actual_value is not None:
                        if actual_value not in variable_value_counts[var_name]:
                            variable_value_counts[var_name][actual_value] = 0
                        variable_value_counts[var_name][actual_value] += 1
    
    logger.info(f"get_matched_ranking_data - processed {records_processed} records")
    
    # Convert to the format expected by the ranking analysis
    result = {}
    
    # Create separate results for each filter/breakout object
    if filter_breakout_ids:
        logger.info("get_matched_ranking_data - Creating individual filter/breakout results")
        result['individual_results'] = {}
        
        for obj in filter_breakout_ids:
            if not isinstance(obj, dict) or 'participant_ids' not in obj:
                continue
                
            obj_name = obj.get('name', 'Unknown')
            obj_type = obj.get('type', 'unknown')
            participant_ids_field = obj.get('participant_ids', '')
            
            if not participant_ids_field:
                continue
                
            # Get participant IDs for this object
            if isinstance(participant_ids_field, str):
                obj_participant_ids = set(pid.strip() for pid in participant_ids_field.split(',') if pid.strip())
            elif isinstance(participant_ids_field, list):
                obj_participant_ids = set(str(pid).strip() for pid in participant_ids_field if str(pid).strip())
            else:
                obj_participant_ids = set()
            
            logger.info(f"get_matched_ranking_data - Processing {obj_type}: {obj_name}")
            
            # Initialize counters for this object
            obj_variable_counts = {}
            for var_name in selected_vars_set:
                obj_variable_counts[var_name] = {}
            
            # Process records for this object only
            obj_records_processed = 0
            for rec in records:
                participant_id = rec.get('participant_id')
                if not participant_id or str(participant_id) not in obj_participant_ids:
                    continue
                
                # Apply other filters if provided (intersection of all filters)
                if filtered_participant_ids and str(participant_id) not in filtered_participant_ids:
                    continue
                
                obj_records_processed += 1
                
                # Process raw_scores for this object
                if 'raw_scores' in rec and isinstance(rec['raw_scores'], dict):
                    for var_name, var_value in rec['raw_scores'].items():
                        if var_name in selected_vars_set:
                            if isinstance(var_value, list) and len(var_value) > 0:
                                actual_value = var_value[0]
                            else:
                                actual_value = var_value
                            
                            if actual_value is not None:
                                if actual_value not in obj_variable_counts[var_name]:
                                    obj_variable_counts[var_name][actual_value] = 0
                                obj_variable_counts[var_name][actual_value] += 1
            
            # Format object results
            obj_result = {}
            for var_name, value_counts in obj_variable_counts.items():
                if value_counts:
                    total_responses = sum(value_counts.values())
                    sorted_values = sorted(value_counts.items(), key=lambda x: x[1], reverse=True)
                    
                    value_counts_with_percentages = {}
                    weighted_total = 0
                    for value, count in sorted_values:
                        percentage = round((count / total_responses) * 100, 2) if total_responses > 0 else 0
                        # Only include non-zero values in the final result
                        if value != 0:
                            weighted_count = count * value
                            weighted_total += weighted_count
                            value_counts_with_percentages[value] = {
                                'count': weighted_count,
                                'percentage': percentage
                            }
                    
                    # Add total to value_counts_with_percentages (sum of weighted counts)
                    value_counts_with_percentages['total'] = {
                        'count': weighted_total,
                        'percentage': 100.0
                    }
                    
                    obj_result[var_name] = {
                        'value_counts': value_counts_with_percentages,
                        'total_responses': total_responses,
                        'unique_values': len([v for v in value_counts.keys() if v != 0])  # Count only non-zero unique values
                    }
            
            result['individual_results'][obj_name] = {
                'type': obj_type,
                'data': obj_result,
                'participants_processed': obj_records_processed,
                'participant_ids': participant_ids_field
            }
            logger.info(f"get_matched_ranking_data - {obj_type.capitalize()} '{obj_name}': {obj_records_processed} records processed")
    
    # Create breakouts section that includes ALL filter_breakout_ids (both filters and breakouts)
    if filter_breakout_ids:
        logger.info("get_matched_ranking_data - Creating breakouts section with ALL filter/breakout objects")
        result['breakouts'] = {}
        
        for obj in filter_breakout_ids:
            if not isinstance(obj, dict) or 'participant_ids' not in obj:
                continue
                
            obj_name = obj.get('name', 'Unknown')
            obj_type = obj.get('type', 'unknown')
            participant_ids_field = obj.get('participant_ids', '')
            
            if not participant_ids_field:
                continue
                
            # Get participant IDs for this object
            if isinstance(participant_ids_field, str):
                obj_participant_ids = set(pid.strip() for pid in participant_ids_field.split(',') if pid.strip())
            elif isinstance(participant_ids_field, list):
                obj_participant_ids = set(str(pid).strip() for pid in participant_ids_field if str(pid).strip())
            else:
                obj_participant_ids = set()
            
            logger.info(f"get_matched_ranking_data - Processing breakout: {obj_name} ({obj_type})")
            
            # Initialize counters for this object
            obj_variable_counts = {}
            for var_name in selected_vars_set:
                obj_variable_counts[var_name] = {}
            
            # Process records for this object only
            obj_records_processed = 0
            for rec in records:
                participant_id = rec.get('participant_id')
                if not participant_id or str(participant_id) not in obj_participant_ids:
                    continue
                
                # Apply other filters if provided (intersection of all filters)
                if filtered_participant_ids and str(participant_id) not in filtered_participant_ids:
                    continue
                
                obj_records_processed += 1
                
                # Process raw_scores for this object
                if 'raw_scores' in rec and isinstance(rec['raw_scores'], dict):
                    for var_name, var_value in rec['raw_scores'].items():
                        if var_name in selected_vars_set:
                            if isinstance(var_value, list) and len(var_value) > 0:
                                actual_value = var_value[0]
                            else:
                                actual_value = var_value
                            
                            if actual_value is not None:
                                if actual_value not in obj_variable_counts[var_name]:
                                    obj_variable_counts[var_name][actual_value] = 0
                                obj_variable_counts[var_name][actual_value] += 1
            
            # Format object results
            obj_result = {}
            for var_name, value_counts in obj_variable_counts.items():
                if value_counts:
                    total_responses = sum(value_counts.values())
                    sorted_values = sorted(value_counts.items(), key=lambda x: x[1], reverse=True)
                    
                    value_counts_with_percentages = {}
                    weighted_total = 0
                    for value, count in sorted_values:
                        percentage = round((count / total_responses) * 100, 2) if total_responses > 0 else 0
                        # Only include non-zero values in the final result
                        if value != 0:
                            weighted_count = count * value
                            weighted_total += weighted_count
                            value_counts_with_percentages[value] = {
                                'count': weighted_count,
                                'percentage': percentage
                            }
                    
                    # Add total to value_counts_with_percentages (sum of weighted counts)
                    value_counts_with_percentages['total'] = {
                        'count': weighted_total,
                        'percentage': 100.0
                    }
                    
                    obj_result[var_name] = {
                        'value_counts': value_counts_with_percentages,
                        'total_responses': total_responses,
                        'unique_values': len([v for v in value_counts.keys() if v != 0])  # Count only non-zero unique values
                    }
            
            result['breakouts'][obj_name] = {
                'type': obj_type,
                'data': obj_result,
                'participants_processed': obj_records_processed,
                'participant_ids': participant_ids_field
            }
            logger.info(f"get_matched_ranking_data - Breakout '{obj_name}': {obj_records_processed} records processed")
    
    # Create overall results (all data combined)
    overall_result = {}
    for var_name, value_counts in variable_value_counts.items():
        if value_counts:  # Only include variables that have data
            total_responses = sum(value_counts.values())
            
            # Sort by count (descending) for ranking
            sorted_values = sorted(value_counts.items(), key=lambda x: x[1], reverse=True)
            
            # Calculate percentages for each value, but exclude zero values from final display
            value_counts_with_percentages = {}
            weighted_total = 0
            for value, count in sorted_values:
                percentage = round((count / total_responses) * 100, 2) if total_responses > 0 else 0
                # Only include non-zero values in the final result
                if value != 0:
                    weighted_count = count * value
                    weighted_total += weighted_count
                    value_counts_with_percentages[value] = {
                        'count': weighted_count,
                        'percentage': percentage
                    }
            
            # Add total to value_counts_with_percentages (sum of weighted counts)
            value_counts_with_percentages['total'] = {
                'count': weighted_total,
                'percentage': 100.0
            }
            
            overall_result[var_name] = {
                'value_counts': value_counts_with_percentages,
                'total_responses': total_responses,
                'unique_values': len([v for v in value_counts.keys() if v != 0])  # Count only non-zero unique values
            }
            logger.info(f"get_matched_ranking_data - {var_name}: {len(value_counts)} unique values, {total_responses} total responses")
    
    # Add overall results to the main result
    result['overall'] = overall_result
    result['summary'] = {
        'total_records_processed': records_processed,
        'filters_applied': len(filter_objects),
        'breakouts_applied': len(breakout_objects)
    }
    
    # Add detailed breakdown for easy access
    result['detailed_breakdown'] = {
        'variables': list(overall_result.keys()),
        'total_variables': len(overall_result),
        'filters': [],
        'breakouts': []
    }
    
    # Add filter details
    if filter_objects:
        for i, filter_obj in enumerate(filter_objects):
            filter_name = filter_obj.get('name', f'Filter {i+1}')
            participant_ids_str = filter_obj.get('participant_ids', '')
            participant_count = len([pid.strip() for pid in participant_ids_str.split(',') if pid.strip()]) if participant_ids_str else 0
            result['detailed_breakdown']['filters'].append({
                'name': filter_name,
                'participant_count': participant_count,
                'participant_ids': participant_ids_str,
                'type': filter_obj.get('type', 'filter')
            })
    
    # Add breakout details
    if breakout_groups:
        for breakout_name, breakout_data in result['breakouts'].items():
            # Find the original breakout object to get type info
            breakout_obj = next((obj for obj in breakout_objects if obj.get('name') == breakout_name), {})
            result['detailed_breakdown']['breakouts'].append({
                'name': breakout_name,
                'participants_processed': breakout_data['participants_processed'],
                'variables_count': len(breakout_data['data']),
                'type': breakout_obj.get('type', 'breakout')
            })
    
    # Display comprehensive summary of all counts and percentages
    logger.info("=" * 80)
    logger.info("COMPREHENSIVE RANKING SUMMARY")
    logger.info("=" * 80)
    
    # Show overall results
    logger.info(f"OVERALL RESULTS ({records_processed} total records processed):")
    for var_name, var_data in overall_result.items():
        logger.info(f"  Variable: {var_name}")
        logger.info(f"    Total Responses: {var_data['total_responses']}")
        logger.info(f"    Unique Values: {var_data['unique_values']}")
        logger.info("    Value Rankings:")
        for value, data in var_data['value_counts'].items():
            logger.info(f"      {value}: {data['count']} responses ({data['percentage']}%)")
        logger.info("")
    
    # Show individual filter/breakout results if available
    if 'individual_results' in result:
        logger.info("INDIVIDUAL FILTER/BREAKOUT RESULTS:")
        for obj_name, obj_data in result['individual_results'].items():
            obj_type = obj_data['type']
            participants_processed = obj_data['participants_processed']
            logger.info(f"  {obj_type.capitalize()}: {obj_name} ({participants_processed} participants)")
            
            for var_name, var_data in obj_data['data'].items():
                logger.info(f"    Variable: {var_name}")
                logger.info(f"      Total Responses: {var_data['total_responses']}")
                logger.info(f"      Unique Values: {var_data['unique_values']}")
                logger.info("      Value Rankings:")
                for value, data in var_data['value_counts'].items():
                    logger.info(f"        {value}: {data['count']} responses ({data['percentage']}%)")
                logger.info("")
    
    # Show breakout results (now includes ALL filter/breakout objects)
    if 'breakouts' in result:
        logger.info("BREAKOUT RESULTS (All Filter/Breakout Objects):")
        for obj_name, obj_data in result['breakouts'].items():
            obj_type = obj_data['type']
            participants_processed = obj_data['participants_processed']
            logger.info(f"  {obj_type.capitalize()}: {obj_name} ({participants_processed} participants)")
            
            for var_name, var_data in obj_data['data'].items():
                logger.info(f"    Variable: {var_name}")
                logger.info(f"      Total Responses: {var_data['total_responses']}")
                logger.info(f"      Unique Values: {var_data['unique_values']}")
                logger.info("      Value Rankings:")
                for value, data in var_data['value_counts'].items():
                    logger.info(f"        {value}: {data['count']} responses ({data['percentage']}%)")
                logger.info("")
        
        # Show comparison table across individual results
        if 'individual_results' in result:
            logger.info("INDIVIDUAL RESULTS COMPARISON TABLE:")
            for var_name in overall_result.keys():
                logger.info(f"  Variable: {var_name}")
                logger.info("    " + "-" * 80)
                
                # Get all unique values across all individual results for this variable
                all_values = set()
                for obj_data in result['individual_results'].values():
                    if var_name in obj_data['data']:
                        all_values.update(obj_data['data'][var_name]['value_counts'].keys())
                
                # Create header
                header = f"{'Value':<10}"
                for obj_name in result['individual_results'].keys():
                    header += f"{obj_name[:20]:<25}"
                header += f"{'Overall':<15}"
                logger.info(f"    {header}")
                logger.info("    " + "-" * 80)
                
                # Create rows for each value
                for value in sorted(all_values, key=lambda x: overall_result[var_name]['value_counts'].get(x, {}).get('count', 0), reverse=True):
                    row = f"{str(value):<10}"
                    
                    # Add data for each individual result
                    for obj_name, obj_data in result['individual_results'].items():
                        if var_name in obj_data['data'] and value in obj_data['data'][var_name]['value_counts']:
                            count = obj_data['data'][var_name]['value_counts'][value]['count']
                            percentage = obj_data['data'][var_name]['value_counts'][value]['percentage']
                            row += f"{count} ({percentage}%){'':<12}"
                        else:
                            row += f"0 (0%){'':<16}"
                    
                    # Add overall data
                    if value in overall_result[var_name]['value_counts']:
                        count = overall_result[var_name]['value_counts'][value]['count']
                        percentage = overall_result[var_name]['value_counts'][value]['percentage']
                        row += f"{count} ({percentage}%)"
                    else:
                        row += f"0 (0%)"
                    
                    logger.info(f"    {row}")
                logger.info("")
        
        # Show comparison table across all breakouts (filters and breakouts)
        logger.info("BREAKOUT COMPARISON TABLE (All Filter/Breakout Objects):")
        for var_name in overall_result.keys():
            logger.info(f"  Variable: {var_name}")
            logger.info("    " + "-" * 80)
            
            # Get all unique values across all breakouts for this variable
            all_values = set()
            for obj_data in result['breakouts'].values():
                if var_name in obj_data['data']:
                    all_values.update(obj_data['data'][var_name]['value_counts'].keys())
            
            # Create header
            header = f"{'Value':<10}"
            for obj_name in result['breakouts'].keys():
                header += f"{obj_name[:20]:<25}"
            header += f"{'Overall':<15}"
            logger.info(f"    {header}")
            logger.info("    " + "-" * 80)
            
            # Create rows for each value
            for value in sorted(all_values, key=lambda x: overall_result[var_name]['value_counts'].get(x, {}).get('count', 0), reverse=True):
                row = f"{str(value):<10}"
                
                # Add data for each object
                for obj_name, obj_data in result['breakouts'].items():
                    if var_name in obj_data['data'] and value in obj_data['data'][var_name]['value_counts']:
                        count = obj_data['data'][var_name]['value_counts'][value]['count']
                        percentage = obj_data['data'][var_name]['value_counts'][value]['percentage']
                        row += f"{count} ({percentage}%){'':<12}"
                    else:
                        row += f"0 (0%){'':<16}"
                
                # Add overall data
                if value in overall_result[var_name]['value_counts']:
                    count = overall_result[var_name]['value_counts'][value]['count']
                    percentage = overall_result[var_name]['value_counts'][value]['percentage']
                    row += f"{count} ({percentage}%)"
                else:
                    row += f"0 (0%)"
                
                logger.info(f"    {row}")
            logger.info("")
    
    # Show filter summary
    if filter_objects:
        logger.info("FILTER SUMMARY:")
        for i, filter_obj in enumerate(filter_objects):
            filter_name = filter_obj.get('name', f'Filter {i+1}')
            participant_ids_str = filter_obj.get('participant_ids', '')
            if participant_ids_str:
                participant_count = len([pid.strip() for pid in participant_ids_str.split(',') if pid.strip()])
                logger.info(f"  {filter_name}: {participant_count} participants")
        logger.info("")
    
    logger.info("=" * 80)
    logger.info(f"FINAL SUMMARY: {len(overall_result)} variables processed")
    logger.info(f"Total records processed: {records_processed}")
    logger.info(f"Filters applied: {len(filter_objects)}")
    logger.info(f"Breakouts applied: {len(breakout_objects)}")
    logger.info("=" * 80)
    
    logger.info(f"get_matched_ranking_data - returning data for {len(overall_result)} variables")
    return result


def get_matched_data_pair(
    survey_ids,
    independent_variables,
    dependent_variables,
    use_zscore=False,
    fill_null=False,
    remove_null=False,
    use_min_max=False,
):
    """
    Fetch and align matched data for independent and dependent variable sets.

    Args:
        survey_ids: List[int] of survey IDs to include
        independent_variables: List[dict] variable descriptors for predictors
        dependent_variables: List[dict] variable descriptors for outcomes
        use_zscore: bool, choose z-scores (True) or raw scores (False)
        fill_null: bool, replace None with '-' in data dicts
        remove_null: bool, drop keys with None values from data dicts

    Returns:
        {
            "independent_records": List[dict],
            "dependent_records": List[dict],
            "common_participant_ids": List[Any]
        }
    """
    # Get records for each set using existing, field-normalizing helper
    independent_records = get_matched_data(
        survey_ids,
        independent_variables or [],
        use_zscore=use_zscore,
        fill_null=fill_null,
        remove_null=remove_null,
        use_min_max=use_min_max,
    )

    dependent_records = get_matched_data(
        survey_ids,
        dependent_variables or [],
        use_zscore=use_zscore,
        fill_null=fill_null,
        remove_null=remove_null,    
        use_min_max=False,
    )

    # Build quick lookups by participant_id
    indep_by_pid = {rec.get("participant_id"): rec for rec in independent_records or []}
    dep_by_pid = {rec.get("participant_id"): rec for rec in dependent_records or []}

    # Compute overlap of participants who appear in either or both sets
    indep_pids = set(pid for pid in indep_by_pid.keys() if pid is not None)
    dep_pids = set(pid for pid in dep_by_pid.keys() if pid is not None)
    common_pids = sorted(list(indep_pids & dep_pids))

    # Ensure records are lists (never None)
    independent_records = independent_records or []
    dependent_records = dependent_records or []

    return {
        "independent_records": independent_records,
        "dependent_records": dependent_records,
        "common_participant_ids": common_pids,
    }

def get_matched_name_pair(
    survey_ids,
    independent_variables,
    dependent_variables,
    use_zscore=False,
    fill_null=False,
    remove_null=False,
    use_min_max=False,
):
    """
    Fetch and align matched data for independent and dependent variable sets.

    Args:
        survey_ids: List[int] of survey IDs to include
        independent_variables: List[dict] variable descriptors for predictors
        dependent_variables: List[dict] variable descriptors for outcomes
        use_zscore: bool, choose z-scores (True) or raw scores (False)
        fill_null: bool, replace None with '-' in data dicts
        remove_null: bool, drop keys with None values from data dicts

    Returns:
        {
            "independent_records": List[dict],
            "dependent_records": List[dict],
            "common_participant_ids": List[Any]
        }
    """
    # Get records for each set using existing, field-normalizing helper
    independent_records = get_matched_name(
        survey_ids,
        independent_variables or [],
        use_zscore=use_zscore,
        fill_null=fill_null,
        remove_null=remove_null,
        use_min_max=use_min_max,
    )

    dependent_records = get_matched_name(
        survey_ids,
        dependent_variables or [],
        use_zscore=use_zscore,
        fill_null=fill_null,
        remove_null=remove_null,    
        use_min_max=False,
    )

    # Build quick lookups by participant_id
    indep_by_pid = {rec.get("participant_id"): rec for rec in independent_records or []}
    dep_by_pid = {rec.get("participant_id"): rec for rec in dependent_records or []}

    # Compute overlap of participants who appear in either or both sets
    indep_pids = set(pid for pid in indep_by_pid.keys() if pid is not None)
    dep_pids = set(pid for pid in dep_by_pid.keys() if pid is not None)
    common_pids = sorted(list(indep_pids & dep_pids))

    # Ensure records are lists (never None)
    independent_records = independent_records or []
    dependent_records = dependent_records or []

    return {
        "independent_records": independent_records,
        "dependent_records": dependent_records,
        "common_participant_ids": common_pids,
    }


def compute_anova_summary(
    independent_records,
    dependent_records,
    independent_variables,
    dependent_variables,
    confidence_level: float = 0.95,
    use_min_max: bool = False,
):
    """
    Build t-test summary using a categorical Dependent variable and multiple Independent variables (numeric).

    Follows the provided flow to compute per-group percentages and significant dependent labels per independent.

    Returns a dict with keys: dependent_mapping, respondents_base, independents[].
    """
    import pandas as pd
    import numpy as np
    import string
    from scipy.stats import ttest_ind

    # Choose first dependent variable name
    dependent_var = None
    for item in (dependent_variables or []):
        name = item.get("variable")
        if name:
            dependent_var = name
            break

    indep_columns = [v.get("variable") for v in (independent_variables or []) if v.get("variable")]

    if not dependent_var or not indep_columns:
        return {
            "dependent_mapping": {},
            "respondents_base": {},
            "independents": []
        }

    # Build participant lookups and align by common participants
    indep_by_pid = {rec.get("participant_id"): rec.get("data", {}) for rec in (independent_records or [])}
    dep_by_pid = {rec.get("participant_id"): rec.get("data", {}) for rec in (dependent_records or [])}
    common_pids = [pid for pid in indep_by_pid.keys() if pid in dep_by_pid]

    # Build DataFrame with Dependent column and independent numeric columns
    rows = []
    for pid in common_pids:
        dep_val = dep_by_pid.get(pid, {}).get(dependent_var)
        row = {"Dependent": dep_val}
        indep_map = indep_by_pid.get(pid, {})
        for col in indep_columns:
            val = indep_map.get(col)
            try:
                if val is None:
                    row[col] = np.nan
                elif isinstance(val, str):
                    row[col] = float(val)
                else:
                    row[col] = float(val)
            except Exception:
                row[col] = np.nan
        rows.append(row)

    if not rows:
        return {
            "dependent_mapping": {},
            "respondents_base": {},
            "independents": []
        }

    df = pd.DataFrame(rows)

    # 1. Identify unique values of Dependent and create label mapping
    unique_dependents = sorted(df["Dependent"].dropna().unique())
    dependent_labels = {dep: string.ascii_uppercase[idx] for idx, dep in enumerate(unique_dependents)}

    # 2. Compute sample sizes per dependent group
    sample_sizes = {
        dependent_labels[dep]: df[df["Dependent"] == dep].shape[0]
        for dep in unique_dependents
    }

    # Determine alpha from confidence level
    try:
        clamped_conf = float(confidence_level)
    except Exception:
        clamped_conf = 0.95
    if clamped_conf <= 0 or clamped_conf >= 1:
        clamped_conf = 0.95
    alpha = 1.0 - clamped_conf

    # 3. Store results for each Independent variable
    summary_data = []
    for indep in indep_columns:
        summary_dict = {dep: [] for dep in unique_dependents}

        # Perform pairwise independent t-test between groups
        # Using Welch t-test (equal_var=False) and one-sided p-values
        # Following the provided algorithm: test only when one mean is higher than the other
        EPS = 1e-9
        for dep_idx, dep1 in enumerate(unique_dependents):
            for dep2 in unique_dependents[dep_idx + 1:]:
                group_1 = df.loc[df["Dependent"] == dep1, indep].dropna()
                group_2 = df.loc[df["Dependent"] == dep2, indep].dropna()

                if len(group_1) <= 1 or len(group_2) <= 1:
                    continue

                # Calculate means first (on raw scale, before any rescaling)
                mean_1 = group_1.mean()
                mean_2 = group_2.mean()
                
                if np.isnan(mean_1) or np.isnan(mean_2):
                    continue

                try:
                    # Use Welch t-test (equal_var=False) as in provided algorithm
                    _, p_two_sided = ttest_ind(group_1, group_2, equal_var=False, nan_policy='omit')
                    
                    if p_two_sided is None or np.isnan(p_two_sided):
                        continue

                    # Convert to one-sided p-value since we care about "higher than"
                    p_one_sided = p_two_sided / 2.0

                    # Only test in direction where one mean is higher than the other
                    # Following the provided algorithm: test only when mean1 > mean2
                    if mean_1 > mean_2 + EPS:
                        # Use one-sided p-value with 0.05 threshold (95% significance)
                        if p_one_sided < 0.05:
                            summary_dict[dep1].append(dependent_labels[dep2])
                    elif mean_2 > mean_1 + EPS:
                        # Test reverse direction: dep2 > dep1
                        if p_one_sided < 0.05:
                            summary_dict[dep2].append(dependent_labels[dep1])
                except Exception:
                    pass

        percentage_row = {}
        sig_dependents_row = {}

        # Build percentage and significance results per group
        for dep in unique_dependents:
            count = len(summary_dict[dep])
            sample_size = df[df["Dependent"] == dep].shape[0]
            indep_sum = df.loc[df["Dependent"] == dep, indep].fillna(0).sum()

            if use_min_max:
                indep_values = df.loc[df["Dependent"] == dep, indep].dropna()
                mean = indep_values.mean() if len(indep_values) > 0 else 0
                # Rescale from -100 to +100 range to 0-100 range
                percentage = round((mean + 100) / 2) if sample_size > 0 else 0
            else:
                percentage = round((indep_sum / sample_size) * 100) if sample_size > 0 else 0
            percentage_row[dependent_labels[dep]] = int(percentage)
            sig_dependents_row[dependent_labels[dep]] = "".join(sorted(summary_dict[dep])) if count > 0 else "..."

        summary_data.append((indep, percentage_row, sig_dependents_row))

    # 4. Build JSON structure with mapping
    summary_json = {
        "dependent_mapping": {str(dep): dependent_labels[dep] for dep in unique_dependents},
        "respondents_base": sample_sizes,
        "independents": []
    }

    for indep, perc_row, sig_row in summary_data:
        summary_json["independents"].append({
            "independent": indep,
            "percentages": perc_row,
            "significant_dependents": sig_row
        })

    # Also include alpha and confidence_level for transparency
    summary_json["alpha"] = round(alpha, 6)
    summary_json["confidence_level"] = round(clamped_conf, 6)
    return summary_json

def debug_database_structure(survey_ids, limit=3):
    """
    Debug function to understand the structure of database records.
    This helps identify what fields are actually available.
    
    Args:
        survey_ids: List of survey IDs to check
        limit: Maximum number of records to examine
    
    Returns:
        Dictionary with debug information
    """
    try:
        records = list(AdvancedRawDataRecord.find({"survey_id": {"$in": survey_ids}}).limit(limit))
        
        debug_info = {
            "total_records_found": len(records),
            "available_fields": set(),
            "sample_record_structure": {},
            "data_field_types": {},
            "recommendations": []
        }
        
        if records:
            # Analyze the first record in detail
            sample_record = records[0]
            debug_info["sample_record_structure"] = {
                "keys": list(sample_record.keys()),
                "participant_id": sample_record.get("participant_id"),
                "survey_id": sample_record.get("survey_id")
            }
            
            # Check what data fields are available
            for record in records:
                for key in record.keys():
                    debug_info["available_fields"].add(key)
                    
                    # Check if it's a data field
                    if key in ['raw_scores', 'z_scores', 'data', 'scores', 'variables', 'responses', 'values']:
                        field_data = record.get(key)
                        if field_data:
                            if isinstance(field_data, dict):
                                debug_info["data_field_types"][key] = {
                                    "type": "dict",
                                    "sample_keys": list(field_data.keys())[:5],
                                    "sample_values": list(field_data.values())[:5]
                                }
                            elif isinstance(field_data, list):
                                debug_info["data_field_types"][key] = {
                                    "type": "list",
                                    "length": len(field_data),
                                    "sample_items": field_data[:3]
                                }
                            else:
                                debug_info["data_field_types"][key] = {
                                    "type": type(field_data).__name__,
                                    "value": str(field_data)[:100]
                                }
            
            # Provide recommendations
            if 'raw_scores' in debug_info["available_fields"] and 'z_scores' in debug_info["available_fields"]:
                debug_info["recommendations"].append("Database has both raw_scores and z_scores fields - this is ideal")
            elif 'raw_scores' in debug_info["available_fields"]:
                debug_info["recommendations"].append("Database has raw_scores but no z_scores - z-score functionality may not work")
            elif 'z_scores' in debug_info["available_fields"]:
                debug_info["recommendations"].append("Database has z_scores but no raw_scores - raw score functionality may not work")
            else:
                debug_info["recommendations"].append("Database has neither raw_scores nor z_scores - check data structure")
                
            if 'data' in debug_info["available_fields"]:
                debug_info["recommendations"].append("Database has 'data' field - this may be the main data source")
        
        return debug_info
        
    except Exception as e:
        return {
            "error": str(e),
            "total_records_found": 0,
            "available_fields": set(),
            "sample_record_structure": {},
            "data_field_types": {},
            "recommendations": ["Error occurred while analyzing database structure"]
        }

# -------- Helper functions for breakouts --------
def extract_group_selected_labels(group_config, selected_index_list):
    """Extract labels from group.config.criteria by indices."""
    labels = []
    try:
        if not group_config or 'criteria' not in group_config or not selected_index_list:
            return labels
        criteria = group_config.get('criteria') or []
        if not isinstance(criteria, list):
            return labels
        for idx in selected_index_list:
            try:
                if isinstance(idx, int) and 0 <= idx < len(criteria):
                    item = criteria[idx]
                    if isinstance(item, dict):
                        label_val = item.get('label')
                        if label_val is not None:
                            labels.append(label_val)
            except Exception:
                continue
    except Exception:
        pass
    return labels


def build_group_paired_labels(group_name, group_id, labels):
    """Build paired labels as {group_name: [group_id, label]} objects."""
    out = []
    if not labels:
        return out
    for lab in labels:
        try:
            out.append({group_name: [group_id, lab]})
        except Exception:
            continue
    return out


def fetch_participant_ids_per_group(survey_ids_list, group_paired_labels):
    """Return participant IDs per group-label pair from AdvancedRawDataRecord.

    Input entries are {group_name: [group_id, label]}.
    Returns a list of dicts with id, name, participant_ids (comma string), sample_size.
    """
    results = []
    if not group_paired_labels:
        return results
    try:
        for obj in group_paired_labels:
            for group_name, data in obj.items():
                if not isinstance(data, (list, tuple)) or len(data) < 2:
                    continue
                group_id, label = data[0], data[1]
                # All Sample special case
                if group_id == 0 and group_name == "All Sample":
                    query = {"survey_id": {"$in": survey_ids_list}}
                    records = AdvancedRawDataRecord.find(query, {"participant_id": 1})
                    pids = [str(r.get("participant_id")) for r in records if r.get("participant_id")]
                    results.append({
                        "id": 0,
                        "name": "All Sample",
                        "participant_ids": ",".join(pids),
                        "sample_size": len(pids)
                    })
                else:
                    query = {
                        "survey_id": {"$in": survey_ids_list},
                        f"raw_scores.{group_name}.3": label
                    }
                    records = AdvancedRawDataRecord.find(query, {"participant_id": 1})
                    pids = [str(r.get("participant_id")) for r in records if r.get("participant_id")]
                    results.append({
                        "id": group_id,
                        "name": f"{group_name}: {label}",
                        "participant_ids": ",".join(pids),
                        "sample_size": len(pids)
                    })
    except Exception:
        return results
    return results

def plot_silhouette_scores(scores):
    """
    Generate a base64 encoded plot of silhouette scores by number of clusters.
    
    Args:
        scores: List of dictionaries containing 'n_clusters' and 'scores' keys
    
    Returns:
        Base64 encoded string of the plot image
    """
    # Prepare data
    n_clusters = [item["n_clusters"] for item in scores]
    silhouette_scores = [item["scores"] for item in scores]

    # Find highest score and its cluster count
    max_score = max(silhouette_scores)
    min_score = min(silhouette_scores)
    max_index = silhouette_scores.index(max_score)
    max_cluster = n_clusters[max_index]

    # Plot settings
    sns.set(style="whitegrid")
    plt.figure(figsize=(8, 5))
    sns.lineplot(x=n_clusters, y=silhouette_scores, marker="o", color="#007acc")
    
    # Highlight highest score point
    sns.scatterplot(
        x=[max_cluster],
        y=[max_score],
        color="red",
        s=120,
        marker="o",
        edgecolor="black",
        linewidth=1.5
    )

    plt.title("Silhouette Scores by Number of Clusters")
    plt.xlabel("Number of Clusters")
    plt.ylabel("Silhouette Score")
    plt.xticks(n_clusters)
    # Ensure axis starts at 0 and allow an extra 0.2 above the highest value without exceeding 1
    upper_limit = min(1.0, max_score + 0.03)
    lower_limit = max(0.0, min_score - 0.005)
    plt.ylim(lower_limit, upper_limit)
    plt.tight_layout()

    # Save to a buffer
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=300, bbox_inches='tight')
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()

    return img_base64

def plot_elbow_scores(inertia_scores):
    """
    Generate a base64 encoded plot of inertia scores by number of clusters (elbow method).
    
    Args:
        inertia_scores: List of dictionaries containing 'n_clusters' and 'scores' keys
    
    Returns:
        Base64 encoded string of the plot image
    """
    # Prepare data
    n_clusters = [item["n_clusters"] for item in inertia_scores]
    inertia_values = [item["scores"] for item in inertia_scores]

    # Find the lowest inertia point (elbow placeholder)
    min_inertia = min(inertia_values)
    min_index = inertia_values.index(min_inertia)
    elbow_cluster = n_clusters[min_index]

    # Plot settings
    sns.set(style="whitegrid")
    plt.figure(figsize=(8, 5))
    sns.lineplot(x=n_clusters, y=inertia_values, marker="o", color="#007acc")
    
    # Highlight the elbow point
    sns.scatterplot(
        x=[elbow_cluster],
        y=[min_inertia],
        color="red",
        s=120,
        marker="o",
        edgecolor="black",
        linewidth=1.5
    )

    plt.title("Inertia Scores by Number of Clusters")
    plt.xlabel("Number of Clusters")
    plt.ylabel("Within-Cluster Sum of Squares (WCSS)")
    plt.xticks(n_clusters)
    plt.tight_layout()

    # Save to a buffer
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=300, bbox_inches='tight')
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()

    return img_base64

def calculate_cluster_metrics(data_matrix, labels, n_clusters):
    """
    Calculate performance metrics for each cluster.
    
    Args:
        data_matrix: numpy array of data points
        labels: cluster labels for each data point
        n_clusters: number of clusters
    
    Returns:
        Dictionary containing metrics for each cluster
    """
    from sklearn.metrics import silhouette_samples
    import numpy as np
    
    metrics = {}
    
    for cluster_id in range(n_clusters):
        # Get data points belonging to this cluster
        cluster_mask = labels == cluster_id
        cluster_data = data_matrix[cluster_mask]
        
        if len(cluster_data) == 0:
            continue
            
        # Basic cluster statistics
        cluster_size = len(cluster_data)
        cluster_center = np.mean(cluster_data, axis=0)
        
        # Calculate within-cluster variance (inertia for this cluster)
        within_cluster_variance = np.mean(np.sum((cluster_data - cluster_center) ** 2, axis=1))
        
        # Calculate silhouette scores for points in this cluster
        silhouette_scores = silhouette_samples(data_matrix, labels)
        cluster_silhouette_scores = silhouette_scores[cluster_mask]
        avg_silhouette = np.mean(cluster_silhouette_scores)
        
        # Calculate cluster compactness (average distance to centroid)
        distances_to_center = np.sqrt(np.sum((cluster_data - cluster_center) ** 2, axis=1))
        avg_distance_to_center = np.mean(distances_to_center)
        max_distance_to_center = np.max(distances_to_center)
        
        # Calculate cluster separation (distance to nearest cluster center)
        other_cluster_centers = []
        for other_id in range(n_clusters):
            if other_id != cluster_id:
                other_mask = labels == other_id
                if np.any(other_mask):
                    other_center = np.mean(data_matrix[other_mask], axis=0)
                    other_cluster_centers.append(other_center)
        
        if other_cluster_centers:
            other_cluster_centers = np.array(other_cluster_centers)
            distances_to_other_centers = np.sqrt(np.sum((cluster_center - other_cluster_centers) ** 2, axis=1))
            min_distance_to_other = np.min(distances_to_other_centers)
        else:
            min_distance_to_other = 0
        
        # Calculate additional coefficients
        std_distance_to_center = np.std(distances_to_center)
        coefficient_of_variation = round(std_distance_to_center / avg_distance_to_center, 4) if avg_distance_to_center > 0 else 0
        
        # Cohesion coefficient (normalized within-cluster sum of squares)
        cohesion_coefficient = round(1 / (1 + within_cluster_variance), 4)
        
        # Density coefficient (relative to cluster radius)
        cluster_radius = max_distance_to_center if max_distance_to_center > 0 else 1
        density_coefficient = round(cluster_size / (cluster_radius ** data_matrix.shape[1]), 4)
        
        # Calculate cluster quality metrics
        cluster_quality = {
            "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
            "size": cluster_size,
            "percentage_of_total": round((cluster_size / len(data_matrix)) * 100, 2),
            "within_cluster_variance": round(within_cluster_variance, 4),
            "avg_silhouette_score": round(avg_silhouette, 4),
            "avg_distance_to_center": round(avg_distance_to_center, 4),
            "max_distance_to_center": round(max_distance_to_center, 4),
            "min_distance_to_nearest_cluster": round(min_distance_to_other, 4),
            "separation_ratio": round(min_distance_to_other / avg_distance_to_center, 4) if avg_distance_to_center > 0 else 0,
            "compactness_score": round(1 / (1 + avg_distance_to_center), 4) if avg_distance_to_center > 0 else 1,
            "coefficient_of_variation": coefficient_of_variation,
            "cohesion_coefficient": cohesion_coefficient,
            "density_coefficient": density_coefficient
        }
        
        metrics[f"cluster_{cluster_id + 1}"] = cluster_quality  # Convert to 1-based indexing
    
    # Add overall cluster distribution metrics
    cluster_sizes = [len(data_matrix[labels == i]) for i in range(n_clusters)]
    metrics["overall"] = {
        "total_clusters": n_clusters,
        "cluster_size_distribution": cluster_sizes,
        "size_balance": round(np.std(cluster_sizes) / np.mean(cluster_sizes), 4) if np.mean(cluster_sizes) > 0 else 0,
        "largest_cluster_size": max(cluster_sizes),
        "smallest_cluster_size": min(cluster_sizes),
        "size_ratio": round(max(cluster_sizes) / min(cluster_sizes), 4) if min(cluster_sizes) > 0 else float('inf')
    }
    
    return metrics

def calculate_cluster_data(data_matrix, labels, n_clusters, participant_ids, records, variable_names=None):
    """
    Calculate additional cluster data including participant assignments, centers, and variable analysis.
    
    Args:
        data_matrix: numpy array of data points
        labels: cluster labels for each data point
        n_clusters: number of clusters
        participant_ids: list of participant IDs
        records: original data records
    
    Returns:
        Dictionary containing cluster data
    """
    import numpy as np
    import pandas as pd
    
    cluster_data = {}
    
    # Get variable names from parameter or from the first record
    if variable_names is None:
        if records and len(records) > 0:
            first_record = records[0]
            if 'data' in first_record:
                variable_names = list(first_record['data'].keys())
            else:
                variable_names = [f"var_{i}" for i in range(data_matrix.shape[1])]
        else:
            variable_names = [f"var_{i}" for i in range(data_matrix.shape[1])]
    
    # Create participant-cluster assignments
    participant_cluster = []
    for i, participant_id in enumerate(participant_ids):
        if i < len(labels):
            participant_cluster.append({
                "participant_id": participant_id,
                "cluster": int(labels[i]) + 1  # Convert to 1-based indexing
            })
    
    # Calculate cluster counts
    cluster_counts = []
    for cluster_id in range(n_clusters):
        count = np.sum(labels == cluster_id)
        cluster_counts.append({
            "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
            "count": int(count),
            "percentage": round((count / len(labels)) * 100, 2)
        })
    
    # Calculate cluster centers
    cluster_centers = []
    for cluster_id in range(n_clusters):
        cluster_mask = labels == cluster_id
        if np.any(cluster_mask):
            center = np.mean(data_matrix[cluster_mask], axis=0)
            cluster_centers.append({
                "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
                "center": center.tolist()
            })
    
    # Calculate cluster means for each variable
    cluster_means = []
    for cluster_id in range(n_clusters):
        cluster_mask = labels == cluster_id
        if np.any(cluster_mask):
            cluster_data_points = data_matrix[cluster_mask]
            means = np.mean(cluster_data_points, axis=0)
            cluster_means.append({
                "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
                "means": means.tolist(),
                "variable_names": variable_names
            })
        else:
            # Handle empty clusters by adding None or zeros
            cluster_means.append({
                "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
                "means": [0.0] * data_matrix.shape[1],  # Use zeros for empty clusters
                "variable_names": variable_names
            })
    
    # Create cluster headers
    cluster_headers = [f"Cluster {i + 1}" for i in range(n_clusters)]  # Convert to 1-based indexing
    
    # Calculate top variables per cluster (variables with highest variance from overall mean)
    top_variables_per_cluster = []
    overall_means = np.mean(data_matrix, axis=0)
    
    for cluster_id in range(n_clusters):
        cluster_mask = labels == cluster_id
        if np.any(cluster_mask):
            # Use the already calculated cluster_means instead of recalculating
            cluster_means_cluster = np.array(cluster_means[cluster_id]["means"])
            
            # Calculate difference from overall mean
            differences = np.abs(cluster_means_cluster - overall_means)
            
            # Create list of (variable_name, difference) tuples
            var_differences = list(zip(variable_names, differences))
            
            # Sort by difference (descending) and take top 5
            var_differences.sort(key=lambda x: x[1], reverse=True)
            top_vars = var_differences[:10]
            
            # Also compute top variables by raw cluster means (no differences)
            var_means = list(zip(variable_names, cluster_means_cluster))
            var_means.sort(key=lambda x: x[1], reverse=True)
            top_means = var_means[:10]
            
            top_variables_per_cluster.append({
                "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
                "top_variables": [
                    {
                        "variable_name": var_name,
                        "difference_from_overall": round(diff, 4)
                    }
                    for var_name, diff in top_vars
                ],
                "top_means": [
                    {
                        "variable_name": var_name,
                        "mean_value": round(float(mean_val), 4)
                    }
                    for var_name, mean_val in top_means
                ]
            })
        else:
            # Handle empty clusters
            top_variables_per_cluster.append({
                "cluster_id": cluster_id + 1,  # Convert to 1-based indexing
                "top_variables": [],
                "top_means": []
            })
    
    cluster_data = {
        "participant_cluster": participant_cluster,
        "cluster_counts": cluster_counts,
        "cluster_centers": cluster_centers,
        "cluster_means": cluster_means,
        "cluster_headers": cluster_headers,
        "top_variables_per_cluster": top_variables_per_cluster
    }
    
    return cluster_data

def _handle_pre_assigned_clusters(records):
    """
    Handle records that already have cluster assignments (cluster_key field).
    Returns cluster metrics without performing clustering analysis.
    
    Args:
        records: List of data records with cluster_key field
    
    Returns:
        Dictionary with cluster metrics for pre-assigned clusters
    """
    import numpy as np
    from collections import Counter
    
    # Get all unique variable names
    all_variable_names = set()
    for rec in records:
        all_variable_names.update(rec.get("data", {}).keys())
    variable_names = sorted(list(all_variable_names))
    
    # Group records by cluster
    cluster_groups = {}
    participant_cluster = []
    
    for rec in records:
        cluster_key = rec.get('cluster_key')
        participant_id = rec.get('participant_id')
        
        if cluster_key:
            if cluster_key not in cluster_groups:
                cluster_groups[cluster_key] = []
            cluster_groups[cluster_key].append(rec)
            participant_cluster.append({
                'participant_id': participant_id,
                'cluster': cluster_key
            })
    
    # Calculate cluster counts
    cluster_counts = [{'cluster': k, 'count': len(v)} for k, v in cluster_groups.items()]
    n_clusters = len(cluster_groups)
    
    # Calculate cluster means for each variable
    cluster_means = []
    cluster_centers = []
    cluster_headers = []
    
    for cluster_key, cluster_records in cluster_groups.items():
        cluster_header = f"Cluster {cluster_key}"
        cluster_headers.append(cluster_header)
        
        # Calculate means for each variable
        cluster_mean_values = {}
        cluster_center_values = []
        
        for var_name in variable_names:
            values = []
            for rec in cluster_records:
                value = rec.get('data', {}).get(var_name)
                if value is not None:
                    try:
                        if isinstance(value, str):
                            value = float(value)
                        values.append(float(value))
                    except (ValueError, TypeError):
                        continue
            
            if values:
                mean_val = np.mean(values)
                cluster_mean_values[var_name] = mean_val
                cluster_center_values.append(mean_val)
            else:
                cluster_mean_values[var_name] = 0.0
                cluster_center_values.append(0.0)
        
        cluster_means.append({
            'cluster': cluster_key,
            'means': cluster_mean_values
        })
        cluster_centers.append(cluster_center_values)
    
    # Calculate top variables per cluster (variables with highest means)
    top_variables_per_cluster = []
    for i, (cluster_key, cluster_records) in enumerate(cluster_groups.items()):
        cluster_mean_data = cluster_means[i]['means']
        # Sort variables by their mean values in descending order
        sorted_vars = sorted(cluster_mean_data.items(), key=lambda x: x[1], reverse=True)
        top_vars = [{'variable': var, 'mean': mean_val} for var, mean_val in sorted_vars[:10]]  # Top 10 variables
        top_variables_per_cluster.append({
            'cluster': cluster_key,
            'top_variables': top_vars
        })
    
    # Create cluster metrics structure similar to normal clustering
    cluster_metrics = [{
        "n_clusters": n_clusters,
        "metrics": [],  # Empty since we're not doing silhouette analysis
        "participant_cluster": participant_cluster,
        "cluster_counts": cluster_counts,
        "cluster_centers": cluster_centers,
        "cluster_means": cluster_means,
        "cluster_headers": cluster_headers,
        "top_variables_per_cluster": top_variables_per_cluster
    }]
    
    return {
        "n_participants": len(records),
        "scores": [],  # No silhouette scores since no clustering was performed
        "best_score": None,  # No best score since no clustering was performed
        "inertia_scores": [],  # No inertia scores since no clustering was performed
        "best_inertia_score": None,  # No best inertia score since no clustering was performed
        "cluster_metrics": cluster_metrics,
        "chart": None,  # No silhouette chart since no clustering was performed
        "elbow_plot": None,  # No elbow plot since no clustering was performed
        "config": {
            "init": None,
            "max_iter": None,
            "random_state": None,
            "algorithm": None,
            "max_clusters": n_clusters,
            "min_clusters": n_clusters,
            "use_zscore": None
        }
    }

def run_silhouette_analysis(records, use_zscore, algorithm=None, init=None, max_clusters=None, min_clusters=None, max_iter=None, random_state=None, fill_null=False, remove_null=False):
    """
    Run silhouette analysis on clustering data with configurable parameters.
    
    Args:
        records: List of data records
        use_zscore: Boolean indicating whether to use z-scores or raw scores
        algorithm: Clustering algorithm to use (default: 'auto')
        init: Initialization method (default: 'k-means++')
        max_clusters: Maximum number of clusters to test (default: 10)
        min_clusters: Minimum number of clusters to test (default: 2)
        max_iter: Maximum iterations for clustering (default: 300)
        random_state: Random state for reproducibility (default: None)
    
    Returns:
        Dictionary containing silhouette analysis results
    """
    
    # Check if records already have cluster_key (pre-assigned clusters)
    if records and any(rec.get('cluster_key') for rec in records):
        return _handle_pre_assigned_clusters(records)
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    import numpy as np
    import math
    
    # Set default values
    algorithm = algorithm or 'auto'
    init = init or 'k-means++'
    max_clusters = max_clusters or 10
    min_clusters = min_clusters or 2
    max_iter = max_iter or 300
    # Handle random_state parameter - could be None, 'none', or a number
    if random_state is None or (isinstance(random_state, str) and random_state.lower() == 'none'):
        random_state = None
    else:
        try:
            random_state = int(random_state)
        except (ValueError, TypeError):
            random_state = None
    
    # Prepare data matrix
    data_matrix = []
    participant_ids = []
    
    # Get all unique variable names to ensure consistency
    all_variable_names = set()
    for rec in records:
        all_variable_names.update(rec.get("data", {}).keys())
    
    variable_names = sorted(list(all_variable_names))
    
    for rec in records:
        participant_ids.append(rec.get("participant_id"))
        data_values = []
        for var_name in variable_names:
            value = rec.get("data", {}).get(var_name)
            
            # Apply the same logic as get_matched_data and variable sample size counting
            if value is not None:
                # Convert to float if it's a string number
                if isinstance(value, str):
                    try:
                        value = float(value)
                    except ValueError:
                        # If it's not a number, use 0.0 for clustering
                        value = 0.0
                data_values.append(float(value))
            elif value is None and fill_null:
                # If fill_null is True, null values are replaced with 0.0 (equivalent to '-')
                data_values.append(0.0)
            elif value is None and remove_null:
                # If remove_null is True, skip this record entirely for this variable
                # This means we need to handle this differently - we'll use NaN and filter later
                data_values.append(float('nan'))
            else:
                # If value is None and neither fill_null nor remove_null, use 0.0
                data_values.append(0.0)
        
        # If remove_null is True, check if this record has any NaN values
        if remove_null and any(math.isnan(v) for v in data_values):
            # Skip this entire record if it has any NaN values
            participant_ids.pop()  # Remove the participant_id we just added
            continue
        else:
            # Replace any NaN values with 0.0 for clustering
            data_values = [0.0 if math.isnan(v) else v for v in data_values]
            data_matrix.append(data_values)
    
    # Convert to numpy array
    data_matrix = np.array(data_matrix, dtype=np.float64)
    
    # Ensure we have enough data points
    if len(data_matrix) < max_clusters:
        max_clusters = len(data_matrix)
    
    if min_clusters >= max_clusters:
        min_clusters = max_clusters - 1
    
    silhouette_scores = []
    inertia_scores = []
    cluster_metrics = []
    
    # Test different numbers of clusters
    for n_clusters in range(min_clusters, max_clusters + 1):
        if n_clusters >= len(data_matrix):
            break
            
        try:
            model = KMeans(
                n_clusters=n_clusters,
                init=init,
                max_iter=max_iter,
                random_state=random_state,
                algorithm=algorithm
            )
            labels = model.fit_predict(data_matrix)
            inertia = model.inertia_
            score = silhouette_score(data_matrix, labels)
            
            # Calculate cluster-specific metrics
            cluster_metrics_n = calculate_cluster_metrics(data_matrix, labels, n_clusters)
            
            # Calculate additional cluster data
            cluster_data = calculate_cluster_data(data_matrix, labels, n_clusters, participant_ids, records, variable_names)
            
            silhouette_scores.append({"n_clusters": n_clusters, "scores": round(score, 4)})
            inertia_scores.append({"n_clusters": n_clusters, "scores": round(inertia, 4)})
            cluster_metrics.append({
                "n_clusters": n_clusters,
                "metrics": cluster_metrics_n,
                "participant_cluster": cluster_data.get("participant_cluster", []),
                "cluster_counts": cluster_data.get("cluster_counts", []),
                "cluster_centers": cluster_data.get("cluster_centers", []),
                "cluster_means": cluster_data.get("cluster_means", []),
                "cluster_headers": cluster_data.get("cluster_headers", []),
                "top_variables_per_cluster": cluster_data.get("top_variables_per_cluster", [])
            })
        except Exception as e:
            # Skip this cluster number if it fails
            continue
    
    if not silhouette_scores:
        return {"status": "error", "message": "No valid clustering results found"}
    
    # Sort by score and add rankings
    sorted_by_score = sorted(silhouette_scores, key=lambda x: x["scores"], reverse=True)
    score_to_rank = {entry["scores"]: idx + 1 for idx, entry in enumerate(sorted_by_score)}
    
    final_scores = []
    for entry in sorted(silhouette_scores, key=lambda x: x["n_clusters"]):
        entry["rank"] = score_to_rank[entry["scores"]]
        final_scores.append(entry)
    
    best_score = max(silhouette_scores, key=lambda x: x["scores"])["scores"]
    best_inertia = min(inertia_scores, key=lambda x: x["scores"])
    
    # Generate plots
    silhouette_plot = plot_silhouette_scores(final_scores)
    elbow_plot = plot_elbow_scores(inertia_scores)
    
    return {
        "n_participants": len(participant_ids),
        "scores": final_scores,
        "best_score": best_score,
        "inertia_scores": inertia_scores,
        "best_inertia_score": best_inertia,
        "cluster_metrics": cluster_metrics,
        "chart": silhouette_plot,
        "elbow_plot": elbow_plot,
        "config": {
            "init": init,
            "max_iter": max_iter,
            "random_state": random_state,
            "algorithm": algorithm,
            "max_clusters": max_clusters,
            "min_clusters": min_clusters,
            "use_zscore": use_zscore
        }
    }

def get_demographic_data(survey_ids, selected_demographics):
    """
    Get demographic data for the specified survey IDs and selected demographic variables.
    
    Args:
        survey_ids: List of survey IDs
        selected_demographics: List of demographic variable objects
    
    Returns:
        List of demographic records
    """
    
    records = list(AdvancedRawDataRecord.find({"survey_id": {"$in": survey_ids}}))
    
    if selected_demographics:
        selected_demo_vars_set = set(v['variable'] for v in selected_demographics if 'variable' in v)
        for rec in records:
            if 'raw_scores' in rec and isinstance(rec['raw_scores'], dict):
                # Extract value (index 3) from [score, brc, minmax_rt, value] for demographic data
                # Backward compatible: if list is shorter, fall back to score at index 0
                def extract_value(entry):
                    if isinstance(entry, list):
                        if len(entry) >= 4:
                            return entry[3]
                        elif len(entry) >= 1:
                            return entry[0]
                        else:
                            return None
                    return entry

                rec['demographic_data'] = {
                    k: extract_value(v)
                    for k, v in rec['raw_scores'].items() if k in selected_demo_vars_set
                }
            else:
                rec['demographic_data'] = {}
    else:
        for rec in records:
            rec['demographic_data'] = {}
    
    return records

def calculate_per_cluster_demographics(demographic_records, cluster_metrics, selected_demographics):
    """
    Calculate demographic breakdowns for each cluster.
    
    Args:
        demographic_records: List of demographic records
        cluster_metrics: List of cluster metrics from silhouette analysis
        selected_demographics: List of selected demographic variables
    
    Returns:
        Dictionary with per-cluster demographic breakdowns
    """
    per_cluster_demographics = {}
    
    # Create a mapping of participant_id to demographic data
    participant_demographics = {}
    for rec in demographic_records:
        participant_id = rec.get('participant_id')
        if participant_id:
            participant_demographics[participant_id] = rec.get('demographic_data', {})
    
    # Process each cluster configuration
    for cluster_config in cluster_metrics:
        n_clusters = cluster_config.get('n_clusters')
        participant_cluster = cluster_config.get('participant_cluster', [])
        
        if not participant_cluster:
            continue
        
        # Create cluster demographics structure
        cluster_demographics = {}
        
        # For each demographic variable
        for demo_var in selected_demographics:
            var_name = demo_var.get('variable')
            if not var_name:
                continue
            
            # Initialize variable breakdown
            var_breakdown = {}
            
            # For each cluster (support both numeric and string cluster identifiers)
            cluster_ids = sorted({p.get('cluster') for p in participant_cluster if p.get('cluster') is not None}, key=lambda x: str(x))
            for cluster_id in cluster_ids:
                cluster_participants = [
                    p for p in participant_cluster 
                    if p.get('cluster') == cluster_id
                ]
                
                # Count values for this variable in this cluster
                value_counts = {}
                total_in_cluster = len(cluster_participants)
                
                for participant in cluster_participants:
                    participant_id = participant.get('participant_id')
                    if participant_id in participant_demographics:
                        value = participant_demographics[participant_id].get(var_name)
                        # Include both null and non-null values
                        if value is None:
                            value_str = "null"
                        else:
                            value_str = str(value)
                        value_counts[value_str] = value_counts.get(value_str, 0) + 1
                
                # Calculate percentages
                cluster_breakdown = []
                for value, count in value_counts.items():
                    percentage = round((count / total_in_cluster) * 100, 2) if total_in_cluster > 0 else 0
                    cluster_breakdown.append({
                        "value": value,
                        "count": count,
                        "percentage": percentage
                    })
                
                # Sort by count descending
                cluster_breakdown.sort(key=lambda x: x['count'], reverse=True)
                
                var_breakdown[f"cluster_{cluster_id}"] = {
                    "total_participants": total_in_cluster,
                    "breakdown": cluster_breakdown
                }
            
            cluster_demographics[var_name] = var_breakdown
        
        per_cluster_demographics[f"{n_clusters}_clusters"] = cluster_demographics
    
    return per_cluster_demographics


def build_brand_mapping(project_id):
    """
    Load all variables for the given ACT project id and build a mapping of BRC (string) -> brand label/equivalent.
    Only processes variables with name 'brand_name' to avoid conflicts with other BRC variables.
    Expected config structure includes a top-level 'criteria' list where
    each criterion has conditions with {var: 'brc', operator: '==', val: 'N'}.
    """
    from app.db.sql import SessionLocalAct
    
    if SessionLocalAct is None:
        # ACT database not configured, return empty mapping
        return {}
    
    db_session = SessionLocalAct()
    try:
        vars = (db_session.query(ActVariable)
                .filter(ActVariable.project_id == project_id)
                .all())
    finally:
        db_session.close()

    if not vars:
        return {}

    mapping = {}
    for var in vars:
        # Only process variables with name 'brand_name' to avoid conflicts with other BRC variables
        if var.name != 'brand_name':
            continue
            
        if not var.config:
            continue
        criteria = var.config.get('criteria', []) if isinstance(var.config, dict) else []
        for item in criteria:
            try:
                conds = item.get('conditions', []) or []
                brc_cond = next((c for c in conds if str(c.get('var')).lower() == 'brc'), None)
                if not brc_cond:
                    continue
                brc_val = str(brc_cond.get('val')) if brc_cond.get('val') is not None else None
                if not brc_val:
                    continue
                brand_name = item.get('equivalent') or item.get('label') or item.get('value')
                if brand_name:
                    mapping[str(brc_val)] = str(brand_name)
            except Exception:
                continue
    return mapping

def get_brc_lookup(survey_id):
    
    """
    Build a lookup of {participant_id: {source: brc}} by scanning analysis records
    for any response-level 'brc' values. If multiple responses have brc, the first
    non-null encountered per source is used.
    """
    brc_map = {}
    records = AdvancedRawDataRecord.find(
        {"survey_id": survey_id},
        {
            "participant_id": 1,
            "data.source": 1,
            "data.responses.brc": 1
        }
    )

    for doc in records:
        pid = doc.get("participant_id")
        if not pid:
            continue
        for block in doc.get("data", []):
            source = block.get("source")
            if not source:
                continue
            if pid not in brc_map:
                brc_map[pid] = {}
            if source in brc_map[pid]:
                # already captured a brc for this source
                continue
            for resp in block.get("responses", []):
                brc_val = resp.get("brc")
                if brc_val is not None:
                    brc_map[pid][source] = brc_val
                    break

    return brc_map

def get_filtered_participant_ids(survey_ids_list, breakouts, db):
    """
    Get participant IDs that match the breakout/filter criteria.
    
    Args:
        survey_ids_list: List of survey IDs
        breakouts: List of breakout/filter objects from frontend
        db: Database session
    
    Returns:
        List of participant IDs (strings) that match ALL breakout criteria (AND logic)
        Returns None if no breakouts provided or all breakouts have id=0 (indicating "all participants", no filtering)
    
    Note:
        - Breakouts with id=0 ("All Sample") are skipped (no filtering applied for those)
        - If all breakouts are skipped or no valid breakouts remain, returns None (no filtering)
    """
    logger = logging.getLogger(__name__)
    
    if not breakouts or len(breakouts) == 0:
        # No filtering - return None to indicate "all participants"
        logger.info("get_filtered_participant_ids - No breakouts provided, returning None (no filtering)")
        return None
    
    logger.info(f"get_filtered_participant_ids - Processing {len(breakouts)} breakout(s) for survey_ids: {survey_ids_list}")
    
    # Collect participant ID sets for each breakout/filter
    participant_sets = []
    processed_breakouts = []
    
    for breakout in breakouts:
        breakout_type = breakout.get('type')
        breakout_id = breakout.get('id')
        
        if breakout_type == 'breakout':
            if breakout_id == 0:
                # "All Sample" - skip filtering for this breakout (no filtering applied)
                # Continue to next breakout without adding any participant set
                logger.info(f"get_filtered_participant_ids - Skipping breakout with id=0 (All Sample - no filtering)")
                continue
            else:
                # Regular breakout - query Group table and get participant IDs
                try:
                    group = db.query(Group).filter(Group.id == breakout_id).first()
                    if not group:
                        logger.warning(f"get_filtered_participant_ids - Group with id={breakout_id} not found, skipping")
                        continue
                    
                    # Get selected criteria indices
                    selected_indices = breakout.get('selected_index', [])
                    if not selected_indices:
                        logger.warning(f"get_filtered_participant_ids - Breakout id={breakout_id} has no selected_index, skipping")
                        continue
                    
                    # Extract labels from group.config.criteria
                    labels = extract_group_selected_labels(group.config, selected_indices)
                    if not labels:
                        logger.warning(f"get_filtered_participant_ids - No labels extracted for breakout id={breakout_id}, skipping")
                        continue
                    
                    logger.info(f"get_filtered_participant_ids - Processing breakout: id={breakout_id}, name='{group.name}', labels={labels}")
                    
                    # Build paired labels for fetch_participant_ids_per_group
                    group_paired_labels = build_group_paired_labels(group.name, group.id, labels)
                    
                    # Get participant IDs per group-label pair
                    participant_ids_per_group = fetch_participant_ids_per_group(survey_ids_list, group_paired_labels)
                    
                    # Collect all participant IDs from all group-label pairs (OR logic within breakout)
                    breakout_pids = set()
                    for group_result in participant_ids_per_group:
                        pids_str = group_result.get('participant_ids', '')
                        if pids_str:
                            pids = [pid.strip() for pid in pids_str.split(',') if pid.strip()]
                            breakout_pids.update(pids)
                    
                    if breakout_pids:
                        participant_sets.append(breakout_pids)
                        processed_breakouts.append(f"breakout(id={breakout_id}, name='{group.name}', participants={len(breakout_pids)})")
                        logger.info(f"get_filtered_participant_ids - Breakout id={breakout_id} matched {len(breakout_pids)} participants")
                    else:
                        logger.warning(f"get_filtered_participant_ids - Breakout id={breakout_id} matched 0 participants")
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    logger.error(f"get_filtered_participant_ids - Error processing breakout id={breakout_id}: {str(e)}")
                    # If query fails, skip this breakout
                    continue
        
        elif breakout_type == 'filter':
            # Filter with specific participant IDs
            try:
                filter_obj = db.query(Filter).filter(Filter.id == breakout_id).first()
                if not filter_obj:
                    logger.warning(f"get_filtered_participant_ids - Filter with id={breakout_id} not found, skipping")
                    continue
                
                # Get participant IDs from filter.details.ids
                details = filter_obj.details or {}
                filter_ids_str = details.get('ids', '')
                
                if filter_ids_str:
                    # Parse comma-separated IDs
                    filter_ids = [str(id.strip()) for id in filter_ids_str.split(',') if id.strip()]
                    if filter_ids:
                        participant_sets.append(set(filter_ids))
                        processed_breakouts.append(f"filter(id={breakout_id}, name='{filter_obj.name}', participants={len(filter_ids)})")
                        logger.info(f"get_filtered_participant_ids - Filter id={breakout_id} ('{filter_obj.name}') has {len(filter_ids)} participants")
                    else:
                        logger.warning(f"get_filtered_participant_ids - Filter id={breakout_id} has empty participant IDs after parsing")
                else:
                    # Check if details.ids exists directly in the breakout object
                    breakout_details = breakout.get('details', {})
                    if isinstance(breakout_details, dict):
                        breakout_ids_str = breakout_details.get('ids', '')
                        if breakout_ids_str:
                            filter_ids = [str(id.strip()) for id in breakout_ids_str.split(',') if id.strip()]
                            if filter_ids:
                                participant_sets.append(set(filter_ids))
                                processed_breakouts.append(f"filter(id={breakout_id}, name='{filter_obj.name}', participants={len(filter_ids)})")
                                logger.info(f"get_filtered_participant_ids - Filter id={breakout_id} ('{filter_obj.name}') has {len(filter_ids)} participants from breakout details")
            except Exception as e:
                import traceback
                traceback.print_exc()
                logger.error(f"get_filtered_participant_ids - Error processing filter id={breakout_id}: {str(e)}")
                # If query fails, skip this filter
                continue
    
    # Return intersection of all sets (AND logic)
    if participant_sets:
        # Log each set size before intersection
        set_sizes = [len(s) for s in participant_sets]
        logger.info(f"get_filtered_participant_ids - Participant set sizes before intersection: {set_sizes}")
        logger.info(f"get_filtered_participant_ids - Processed breakouts: {processed_breakouts}")
        
        final_participants = set.intersection(*participant_sets)
        final_count = len(final_participants)
        logger.info(f"get_filtered_participant_ids - Final filtered participant count: {final_count} (intersection of {len(participant_sets)} sets)")
        return list(final_participants)
    
    # If no valid breakouts, return None (all participants)
    logger.info("get_filtered_participant_ids - No valid breakouts processed, returning None (no filtering)")
    return None
