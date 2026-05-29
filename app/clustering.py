# Flask imports removed for FastAPI compatibility
from sqlalchemy.ext.hybrid import hybrid_property  # type: ignore
from sqlalchemy.sql import text, func, select  # type: ignore

import os
import io
import base64
import numpy as np
from collections import Counter, defaultdict
import matplotlib.pyplot as plt
import seaborn as sns

from sklearn.metrics import silhouette_score
from sklearn.cluster import KMeans

# Flask-specific database imports removed

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, Alignment
from openpyxl.styles import PatternFill
from openpyxl.formatting.rule import ColorScaleRule


from app.db.sql import SessionLocal, AnalysisCluster, AnalysisProject
from app.db.mongo import ZScoreRecord, RawScoreRecord, AnalysisRecord, DemographicRecord

from app.helpers import _get_all_scores, clean_var_name, normalize_text
# sanctum_protected removed for FastAPI compatibility

def load_score_data(project_id, use_zscore, fillNull):
    source_key = "zscores" if use_zscore == "true" else "raw_scores"
    docs = list(ZScoreRecord.find({"project_id": project_id})) if use_zscore == "true" else list(RawScoreRecord.find({"project_id": project_id}))

    if not docs:
        return None, None, None, f"No {'z-score' if use_zscore == 'true' else 'raw score'} data found"

    from collections import Counter
    data_matrix = []
    participant_ids = []
    variable_participant_counts = Counter()

    for doc in docs:
        combined_scores = {}
        for source in doc[source_key]:
            combined_scores.update(source["data"])

        participant_ids.append(doc["participant_id"])

        for key, value in combined_scores.items():
            if value is not None:
                variable_participant_counts[key] += 1

        if fillNull == "true":
            data_matrix.append([
                combined_scores.get(key) if combined_scores.get(key) is not None else 0.0
                for key in sorted(combined_scores)
            ])
        else:
            data_matrix.append([
                combined_scores[key]
                for key in sorted(combined_scores)
                if combined_scores[key] is not None
            ])

    return data_matrix, participant_ids, variable_participant_counts, None


def validate_vectors(data_matrix, participant_ids, remove, variable_participant_counts):
    from collections import Counter

    lengths = list(map(len, data_matrix))
    length_counts = Counter(lengths)

    if len(length_counts) != 1:
        detailed_lengths = [{"participant_id": pid, "length": len(vec)} for pid, vec in zip(participant_ids, data_matrix)]
        summary = [{"length": l, "count": c} for l, c in sorted(length_counts.items())]

        if remove == "true":
            most_common_length = length_counts.most_common(1)[0][0]
            filtered = [
                (pid, vec)
                for pid, vec in zip(participant_ids, data_matrix)
                if len(vec) == most_common_length
            ]

            if len(filtered) < 2:
                return None, None, {
                    "status": "error",
                    "message": "Not enough valid participants after filtering"
                }

            participant_ids, data_matrix = zip(*filtered)
            return list(participant_ids), list(data_matrix), None
        else:
            return None, None, {
                "status": "error",
                "message": "Inconsistent score vector lengths among participants",
                "summary": summary,
                "variable_counts": dict(variable_participant_counts),
                "details": detailed_lengths
            }

    return participant_ids, data_matrix, None


def run_silhouette_analysis(project_id, user_id, args):
    v_init = args.get('init', 'k-means++').strip()
    v_max_iter = int(args.get('max_iter', 300))
    v_rand_state = args.get('rand_state', 'None').strip()
    v_algorithm = args.get('algorithm', 'auto').strip()
    cluster_input = int(args.get('cluster_input', 2))
    remove = args.get('remove', 'false').lower()
    fillNull = args.get('fillNull', 'false').lower()
    use_zscore = args.get('use_zscore', 'true').lower()
    trial_name = args.get('trial_name').strip()

    # Load Data
    data_matrix, participant_ids, variable_participant_counts, error_msg = load_score_data(project_id, use_zscore, fillNull)
    if error_msg:
        return {"status": "error", "message": error_msg}

    # Validate Vectors
    participant_ids, data_matrix, error_data = validate_vectors(data_matrix, participant_ids, remove, variable_participant_counts)
    if error_data:
        return error_data

    data_matrix = np.array(data_matrix, dtype=np.float64)
    rand_state = None if v_rand_state.lower() == "none" else int(v_rand_state)

    silhouette_scores, inertia_scores = [], []

    for n_clusters in range(2, cluster_input + 1):
        if n_clusters >= len(data_matrix):
            break

        model = KMeans(
            n_clusters=n_clusters,
            init=v_init,
            max_iter=v_max_iter,
            random_state=rand_state,
            algorithm=v_algorithm
        )
        labels = model.fit_predict(data_matrix)
        inertia = model.inertia_
        score = silhouette_score(data_matrix, labels)

        silhouette_scores.append({"n_clusters": n_clusters, "scores": round(score, 4)})
        inertia_scores.append({"n_clusters": n_clusters, "scores": round(inertia, 4)})

    sorted_by_score = sorted(silhouette_scores, key=lambda x: x["scores"], reverse=True)
    score_to_rank = {entry["scores"]: idx + 1 for idx, entry in enumerate(sorted_by_score)}

    final_scores = []
    for entry in sorted(silhouette_scores, key=lambda x: x["n_clusters"]):
        entry["rank"] = score_to_rank[entry["scores"]]
        final_scores.append(entry)

    img_base64 = plot_silhouette_scores(final_scores)
    elbow_base64 = plot_elbow_scores(inertia_scores)

    best_inertia = min(inertia_scores, key=lambda x: x["scores"])
    best_score = max(silhouette_scores, key=lambda x: x["scores"])["scores"]

    return {
        "status": "success",
        "project_id": project_id,
        "n_participants": len(participant_ids),
        "scores": final_scores,
        "best_score": best_score,
        "chart": img_base64,
        "elbow_plot": elbow_base64,
        "inertia_scores": inertia_scores,
        "best_inertia_score": best_inertia,
        'config': {
            "trial_name": trial_name,
            "user_id": user_id,
            "init": v_init,
            "max_iter": v_max_iter,
            "rand_state": v_rand_state,
            "algorithm": v_algorithm,
            "cluster_input": cluster_input,
            "fillNull": fillNull,
            "remove": remove,
            "use_zscore": use_zscore
        },
    }

def load_clustering_data(project_id, config):
    fillNull = config.get("fillNull", "false").lower()
    use_zscore = config.get("use_zscore", "false").lower()

    data_matrix = []
    participant_ids = []
    variable_participant_counts = Counter()
    all_variable_names = set()

    if use_zscore == "true":
        docs = list(ZScoreRecord.find({"project_id": project_id}))
        source_key = "zscores"
    else:
        docs = list(RawScoreRecord.find({"project_id": project_id}))
        source_key = "raw_scores"

    if not docs:
        return None, None, None, None, {
            "status": "error",
            "message": f"No {'z-score' if use_zscore == 'true' else 'raw score'} data found"
        }

    for doc in docs:
        combined_scores = {}
        for source in doc.get(source_key, []):
            combined_scores.update(source.get("data", {}))

        participant_ids.append(doc.get("participant_id"))

        for key, value in combined_scores.items():
            if value is not None:
                variable_participant_counts[key] += 1
                all_variable_names.add(key)

        sorted_keys = sorted(combined_scores.keys())

        if fillNull == "true":
            data_matrix.append([
                combined_scores.get(k, 0.0) if combined_scores.get(k) is not None else 0.0 for k in sorted_keys
            ])
        else:
            data_matrix.append([
                combined_scores[k] for k in sorted_keys if combined_scores.get(k) is not None
            ])

    return data_matrix, participant_ids, all_variable_names, variable_participant_counts, None


def validate_clustering_vectors(data_matrix, participant_ids, config, variable_participant_counts):
    remove = config.get("remove", "false").lower()
    lengths = list(map(len, data_matrix))
    length_counts = Counter(lengths)

    if len(length_counts) != 1:
        detailed_lengths = [{"participant_id": pid, "length": len(vec)} for pid, vec in zip(participant_ids, data_matrix)]
        summary = [{"length": l, "count": c} for l, c in sorted(length_counts.items())]

        if remove == "true":
            most_common_length = length_counts.most_common(1)[0][0]
            filtered = [
                (pid, vec)
                for pid, vec in zip(participant_ids, data_matrix)
                if len(vec) == most_common_length
            ]
            if len(filtered) < 2:
                return None, None, {
                    "status": "error",
                    "message": "Not enough valid participants after filtering"
                }
            participant_ids, data_matrix = zip(*filtered)
            return list(participant_ids), list(data_matrix), None
        else:
            return None, None, {
                "status": "error",
                "message": "Inconsistent score vector lengths among participants",
                "summary": summary,
                "details": detailed_lengths,
                "variable_counts": dict(variable_participant_counts)
            }

    return participant_ids, data_matrix, None

def run_kmeans_clustering(data_matrix, participant_ids, all_variable_names, n_clusters, config):
    data_matrix = np.array(data_matrix, dtype=np.float64)

    if n_clusters > len(data_matrix):
        return {
            "status": "error",
            "message": "Number of clusters cannot exceed number of participants."
        }

    rand_state_val = config.get("rand_state", "none").lower()
    rand_state = None if rand_state_val == "none" else int(rand_state_val)

    model = KMeans(
        n_clusters=n_clusters,
        init=config.get("init", "k-means++"),
        max_iter=int(config.get("max_iter", 300)),
        random_state=rand_state,
        algorithm=config.get("algorithm", "lloyd")
    )
    labels = model.fit_predict(data_matrix)

    cluster_counts_raw = Counter(labels)
    cluster_counts = {int(k + 1): int(v) for k, v in cluster_counts_raw.items()}

    total_participants = len(data_matrix)

    cluster_count_table = []
    for cluster_num in range(1, n_clusters + 1):
        count = cluster_counts.get(cluster_num, 0)
        percentage = (count / total_participants) * 100
        cluster_count_table.append({
            "Cluster": cluster_num,
            "Count": float(count),
            "Percentage": round(percentage, 2)
        })

    valid_count = float(sum(cluster_counts.values()))
    valid_percentage = (valid_count / total_participants) * 100
    missing_count = float(total_participants - valid_count)
    missing_percentage = (missing_count / total_participants) * 100

    cluster_count_table.append({
        "Cluster": "Valid",
        "Count": valid_count,
        "Percentage": round(valid_percentage, 2)
    })
    cluster_count_table.append({
        "Cluster": "Missing",
        "Count": missing_count,
        "Percentage": round(missing_percentage, 2)
    })

    cluster_means = []
    for i in range(n_clusters):
        cluster_data = data_matrix[labels == i]
        means = cluster_data.mean(axis=0)
        cluster_means.append(means)

    sorted_variables = sorted(all_variable_names)
    result = []
    for idx, variable in enumerate(sorted_variables):
        var_result = {
            'var_name': variable,
            'mean': [cluster_means[i][idx] for i in range(n_clusters)]
        }
        result.append(var_result)

    cluster_headers = ["Variables"] + [f"Cluster {i+1}" for i in range(n_clusters)]

    top_variables_per_cluster = []
    for cluster_idx in range(n_clusters):
        cluster_vars = [
            (variable, cluster_means[cluster_idx][var_idx])
            for var_idx, variable in enumerate(sorted_variables)
        ]
        sorted_vars = sorted(cluster_vars, key=lambda x: x[1], reverse=True)
        top_variables_per_cluster.append({
            "cluster": ["Variables"] + [f"Cluster {cluster_idx+1}"],
            "top_variables": sorted_vars[:10]
        })

    participant_cluster_pairs = [
        {"participant_id": pid, "cluster": int(label) + 1}
        for pid, label in zip(participant_ids, labels)
    ]

    return {
        "participant_cluster": participant_cluster_pairs,
        "cluster_counts": cluster_count_table,
        "cluster_centers": model.cluster_centers_.tolist(),
        "n_clusters": n_clusters,
        "cluster_means": result,
        "cluster_headers": cluster_headers,
        "top_variables_per_cluster": top_variables_per_cluster
    }

def compute_demographics_by_cluster(project_id, participant_cluster_pairs):
    project = AnalysisProject.query.get(project_id)
    if not project or not project.demographic_variables:
        return {"status": "error", "message": "Demographic variables not configured in project."}

    demographic_vars = project.demographic_variables.get('selectedDemoVars')
    demographic_var_keys = {normalize_text(var_def["variable"]) for var_def in demographic_vars}

    pid_to_cluster = {pair["participant_id"]: str(pair["cluster"]) for pair in participant_cluster_pairs}

    if not pid_to_cluster:
        return {"status": "error", "message": "No participant IDs provided."}

    result = {}
    for demo_var in demographic_var_keys:
        result[demo_var] = {}

    records = DemographicRecord.find({"project_id": project_id})
    cluster_totals = Counter()
    counts = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: {"count": 0, "labels": set()})))

    for record in records:
        pid = record.get("participant_id")
        cluster = pid_to_cluster.get(pid)
        if cluster is None:
            continue

        cluster_totals[cluster] += 1

        for demo in record.get("demographics", []):
            source_data = demo.get("data", {})
            for var, value in source_data.items():
                if var in demographic_var_keys:
                    if isinstance(value, list) and len(value) == 2:
                        label, score = value[0], value[1]
                        score = score if score is not None else "Missing"
                        counts[var][cluster][score]["count"] += 1
                        counts[var][cluster][score]["labels"].add(label)
                    else:
                        # Fallback for bad or missing format
                        score = "Missing"
                        counts[var][cluster][score]["count"] += 1
                        counts[var][cluster][score]["labels"].add("Unknown")

    if not cluster_totals:
        return {"status": "error", "message": "No demographic data found for participants."}

    demographics_result = {}

    for demo_var in demographic_var_keys:
        var_result = {}
        for cluster_key, score_counts in counts[demo_var].items():
            cluster_total = cluster_totals.get(cluster_key, 0)
            if not cluster_total:
                continue

            result_array = []
            for score, data in score_counts.items():
                result_array.append({
                    "values": sorted(data["labels"]),  # <-- Replace values with label array here
                    "count": data["count"],
                    "percentage": round(data["count"] / cluster_total * 100, 2)
                })

            result_array.sort(key=lambda x: x["count"], reverse=True)
            var_result[cluster_key] = result_array

        demographics_result[demo_var] = var_result

    return demographics_result

    
# def compute_demographics(project_id, participant_cluster_pairs):
#     project = AnalysisProject.query.get(project_id)
#     if not project or not project.demographic_variables:
#         return {"status": "error", "message": "Demographic variables not configured in project."}

#     demographic_vars = project.demographic_variables.get('selectedDemoVars')
#     if not demographic_vars:
#         return {"status": "error", "message": "No demographic variables selected."}

#     demographic_var_keys = {var_def["variable"] for var_def in demographic_vars}

#     pid_to_cluster = {entry["participant_id"]: str(entry["cluster"]) for entry in participant_cluster_pairs}
#     participant_ids = list(pid_to_cluster.keys())
#     if not participant_ids:
#         return {"status": "error", "message": "No participants provided."}

#     # Projection: Only fetch 'participant_id' and 'data.responses' fields
#     projection = {"participant_id": 1, "data.responses": 1}

#     records_cursor = AnalysisRecord.find({
#         "workspace_id": project.analysis_folders_id,
#         "participant_id": {"$in": participant_ids}
#     }, projection)

#     records = list(records_cursor)
#     if not records:
#         return {"status": "error", "message": "No AnalysisRecord data found for participants."}

#     value_counts = defaultdict(lambda: defaultdict(Counter))
#     cluster_sizes = Counter()

#     for record in records:
#         pid = record.get("participant_id")
#         cluster = pid_to_cluster.get(pid)
#         if cluster is None:
#             continue

#         cluster_sizes[cluster] += 1

#         for part in record.get("data", []):
#             for response in part.get("responses", []):
#                 var = response.get("variable")
#                 if var not in demographic_var_keys:
#                     continue

#                 value = response.get("value") or "Missing"
#                 score = response.get("score") or "Missing"
#                 value_counts[var][cluster][(score, value)] += 1

#     demographics_result = {}

#     for var_key in demographic_var_keys:
#         var_result = {}
#         for cluster_key, value_counter in value_counts[var_key].items():
#             cluster_total = cluster_sizes.get(cluster_key, 0)
#             if cluster_total == 0:
#                 continue

#             # Group by score and values
#             score_group = defaultdict(list)
#             for (score, value), count in value_counter.items():
#                 percentage = round(count / cluster_total * 100, 2)
#                 score_group[score].append({
#                     "value": value,
#                     "count": count,
#                     "percentage": percentage
#                 })

#             # Sort within each score group by count descending
#             sorted_score_groups = []
#             for score, items in score_group.items():
#                 items.sort(key=lambda x: x["count"], reverse=True)
#                 sorted_score_groups.append({
#                     "score": score,
#                     "data": items
#                 })

#             # Sort score groups by their total counts descending
#             sorted_score_groups.sort(
#                 key=lambda grp: sum(item["count"] for item in grp["data"]),
#                 reverse=True
#             )

#             var_result[cluster_key] = sorted_score_groups

#         demographics_result[var_key] = var_result

#     return demographics_result

def parse_analysis_data(project_id, data):
    if not data:
        return None, "No data provided"

    cluster_data = data.get("cluster")
    silhouette_data = data.get("silhouette")
    project = AnalysisProject.query.get(project_id)
    if not project:
        return None, "Project not found"

    # Retrieve config flags (always a dict because of MutableDict + db.JSON)
    include_demographics = project.config.get('include_demographics', False)
    include_mean_scores = project.config.get('include_mean_scores', False)
    include_top_variables = project.config.get('include_top_variables', False)

    if not isinstance(cluster_data, dict) or not isinstance(silhouette_data, dict):
        return None, "Invalid cluster or silhouette data format"

    config = silhouette_data.get("config", {})
    user_id = config.get("user_id")
    trial_name = config.get("trial_name")

    if user_id is None or trial_name is None:
        return None, "Missing user_id or trial_name in silhouette data"

    # Clean silhouette data (exclude config block)
    silhouette_data_clean = {k: v for k, v in silhouette_data.items() if k != "config"}

    # Build config_clean by copying silhouette config values (except user_id and trial_name)
    config_clean = {k: v for k, v in config.items() if k not in ["trial_name", "user_id"]}

    # Add project config flags into config_clean
    config_clean.update({
        "include_demographics": include_demographics,
        "include_mean_scores": include_mean_scores,
        "include_top_variables": include_top_variables
    })

    # Validate n_clusters
    n_clusters = cluster_data.get("n_clusters")
    if n_clusters is None:
        return None, "Missing n_clusters in cluster data"

    # Build cluster_data_clean
    cluster_data_clean = {
        "participant_cluster": cluster_data.get("participant_cluster", []),
        "cluster_counts": cluster_data.get("cluster_counts", []),
        "cluster_centers": cluster_data.get("cluster_centers", []),
        "n_clusters": n_clusters,
        "cluster_means": cluster_data.get("cluster_means", []),
        "cluster_headers": cluster_data.get("cluster_headers", []),
        "top_variables_per_cluster": cluster_data.get("top_variables_per_cluster", [])
    }

    # Optionally include demographics if config enabled
    if include_demographics:
        cluster_data_clean["demographics"] = cluster_data.get("demographics_by_cluster", [])

    # Final parsed result
    parsed_data = {
        "user_id": user_id,
        "project_id": project_id,
        "trial_name": trial_name,
        "config_clean": config_clean,
        "cluster_data": cluster_data_clean,
        "silhouette_data_clean": silhouette_data_clean
    }

    return parsed_data, None


def save_analysis_to_db(parsed_data, db_session=None):
    if db_session is None:
        db_session = SessionLocal()
        should_close = True
    else:
        should_close = False
    
    try:
        new_cluster_analysis = AnalysisCluster(
            user_id=parsed_data["user_id"],
            analysis_project_id=parsed_data["project_id"],
            trial_name=parsed_data["trial_name"],
            config=parsed_data["config_clean"],
            cluster=parsed_data["cluster_data"],
            silhouette=parsed_data["silhouette_data_clean"],
            result=None
        )

        db_session.add(new_cluster_analysis)
        db_session.commit()
    finally:
        if should_close:
            db_session.close()


def plot_elbow_scores(inertia_scores):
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
    plt.savefig(buf, format='png')
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()

    return img_base64

def get_cluster_data(cluster_id, workspace_id, headerName):
    cluster_result = AnalysisCluster.query.get_or_404(cluster_id)
    include_demographics = cluster_result.config.get('include_demographics', False)

    data = cluster_result.cluster or {}

    participant_cluster_data = data.get("participant_cluster", [])
    cluster_means = data.get("cluster_means", [])
    top_variables_per_cluster = data.get("top_variables_per_cluster", [])
    cluster_headers = data.get("cluster_headers", [])
    cluster_counts = data.get("cluster_counts", [])
    demographics = data.get("demographics", {}) if include_demographics else {}

    cluster_lookup = {
        item['participant_id']: item['cluster']
        for item in participant_cluster_data
    }

    all_scores = _get_all_scores(workspace_id)

    return {
        "cluster_lookup": cluster_lookup,
        "all_scores": all_scores,
        "cluster_means": cluster_means,
        "demographics": demographics,
        "top_variables_per_cluster": top_variables_per_cluster,
        "cluster_headers": cluster_headers,
        "cluster_counts": cluster_counts,
        "headerName": headerName,
        "include_demographics": include_demographics
    }

def create_cluster_workbook(data, include_respondent=False):
    # === Config ===
    uniform_width = 18
    font_name = 'Mulish'
    header_font = Font(name=font_name, bold=True)
    title_font = Font(name=font_name, bold=True, size=12)
    normal_font = Font(name=font_name)
    alignment_center = Alignment(horizontal="center", vertical="center")

    cluster_lookup = data['cluster_lookup']
    all_scores = data['all_scores']
    cluster_means = data['cluster_means']
    demographics = data['demographics']
    top_variables_per_cluster = data['top_variables_per_cluster']
    cluster_headers = data['cluster_headers']
    cluster_counts = data['cluster_counts']
    headerName = data['headerName']
    include_demographics = data['include_demographics']

    # Map raw var -> cleaned var
    var_name_map = {item['var']: clean_var_name(item['var']) for p in all_scores for item in p['data']}
    cleaned_variables = sorted(set(var_name_map.values()))

    wb = Workbook()

    # Helper: set header row styling
    def style_header(ws, cols):
        for col in range(1, cols + 1):
            ws.cell(row=1, column=col).font = header_font
            ws.column_dimensions[get_column_letter(col)].width = uniform_width

    # === Respondent Level + Cluster Sheet (if applicable) ===
    if include_respondent:
        ws_scores = wb.active
        ws_scores.title = "Respondent Level + Cluster"
        scores_headers = [headerName, "Respondent ID"] + cleaned_variables
        ws_scores.append(scores_headers)
        style_header(ws_scores, len(scores_headers))

        for participant in all_scores:
            pid = participant['participant_id']
            cluster_value = cluster_lookup.get(pid, "-")
            var_scores = {var_name_map[item['var']]: item['score'] for item in participant['data']}
            row = [cluster_value, pid] + [var_scores.get(var, '-') for var in cleaned_variables]
            ws_scores.append(row)
    else:
        ws_clusters = wb.active
        ws_clusters.title = "Cluster IDs"
        ws_clusters.append([headerName, "Respondent ID"])
        style_header(ws_clusters, 2)

        for participant in all_scores:
            pid = participant['participant_id']
            cluster_value = cluster_lookup.get(pid, "-")
            ws_clusters.append([cluster_value, pid])

    # === Cluster Means Sheet ===
    if cluster_means:
        ws_means = wb.create_sheet("Cluster Means")
        ws_means.append(cluster_headers)
        style_header(ws_means, len(cluster_headers))

        for row in cluster_means:
            ws_means.append([row['var_name']] + row['mean'])

        # Apply 3-color scale conditional formatting row-wise (for each var_name's cluster means)
        if cluster_means:
            start_data_row = 2  # data starts at row 2
            end_data_row = ws_means.max_row
            num_clusters = len(cluster_headers) - 1  # excluding 'var_name' column

            for row_idx in range(start_data_row, end_data_row + 1):
                start_col_idx = 2  # starting from column B
                end_col_idx = num_clusters + 1  # up to cluster columns
                start_letter = get_column_letter(start_col_idx)
                end_letter = get_column_letter(end_col_idx)
                range_str = f"{start_letter}{row_idx}:{end_letter}{row_idx}"

                color_scale_rule = ColorScaleRule(
                    start_type='min', start_color='F8696B',
                    mid_type='percentile', mid_value=50, mid_color='FFEB84',
                    end_type='max', end_color='63BE7B'
                )
                ws_means.conditional_formatting.add(range_str, color_scale_rule)

    # === Top Variables Sheet ===
    ws_topvars = wb.create_sheet("Top Variables")
    for cluster_data in top_variables_per_cluster:
        cluster_name = cluster_data['cluster'][1]
        ws_topvars.append([f"{cluster_name} Top Variables"])
        title_row = ws_topvars.max_row
        ws_topvars.cell(row=title_row, column=1).font = title_font
        ws_topvars.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=2)

        ws_topvars.append(["Variable", "Mean Score"])
        header_row = ws_topvars.max_row
        for col in range(1, 3):
            ws_topvars.cell(row=header_row, column=col).font = header_font
            ws_topvars.column_dimensions[get_column_letter(col)].width = uniform_width

        for variable, score in cluster_data['top_variables']:
            ws_topvars.append([variable, score])
        ws_topvars.append([])

    # === Cluster Counts Sheet ===
    if cluster_counts:
        ws_counts = wb.create_sheet("Cluster Counts")
        ws_counts.append(["Cluster", "Count", "Percentage"])
        style_header(ws_counts, 3)

        for count_row in cluster_counts:
            ws_counts.append([count_row["Cluster"], count_row["Count"], count_row["Percentage"]])

        # Apply 3-color scale conditional formatting to 'Percentage' column excluding 'Valid' and 'Missing'
        start_data_row = 2  # data starts from row 2
        end_data_row = ws_counts.max_row
        percentage_col_letter = get_column_letter(3)  # column C is 'Percentage'

        # Build conditional formatting ranges for non-'Valid' and non-'Missing' rows
        ranges_to_format = []
        for row_idx in range(start_data_row, end_data_row + 1):
            cluster_value = ws_counts.cell(row=row_idx, column=1).value  # column A is 'Cluster'
            if cluster_value not in ["Valid", "Missing"]:
                cell_address = f"{percentage_col_letter}{row_idx}"
                ranges_to_format.append(cell_address)

        if ranges_to_format:
            range_str = " ".join(ranges_to_format)
            color_scale_rule = ColorScaleRule(
                start_type='min', start_color='F8696B',
                mid_type='percentile', mid_value=50, mid_color='FFEB84',
                end_type='max', end_color='63BE7B'
            )
            ws_counts.conditional_formatting.add(range_str, color_scale_rule)

    # === Demographics Sheet ===
    if include_demographics and demographics:
        ws_demos = wb.create_sheet("Demographics")

        num_clusters = len(next(iter(demographics.values())))
        cluster_names = [f"Cluster {name}" for name in next(iter(demographics.values())).keys()]
        total_columns = num_clusters * 2 + 2  # Group + Label + clusters (freq + pct)

        # Header Row 1
        ws_demos.append(["", "", "Frequency"] + [""] * (num_clusters - 1) + ["Percentage"] + [""] * (num_clusters - 1))
        hr1 = ws_demos.max_row
        ws_demos.merge_cells(start_row=hr1, start_column=3, end_row=hr1, end_column=2 + num_clusters)
        ws_demos.merge_cells(start_row=hr1, start_column=3 + num_clusters, end_row=hr1, end_column=2 + num_clusters * 2)

        ws_demos.cell(row=hr1, column=3).alignment = alignment_center
        ws_demos.cell(row=hr1, column=3).font = header_font
        ws_demos.cell(row=hr1, column=3 + num_clusters).alignment = alignment_center
        ws_demos.cell(row=hr1, column=3 + num_clusters).font = header_font

        # Header Row 2 — cluster names row
        ws_demos.append(["", ""] + cluster_names + cluster_names)
        hr2 = ws_demos.max_row

        for col in range(1, total_columns + 1):
            ws_demos.cell(row=hr2, column=col).font = header_font
            ws_demos.column_dimensions[get_column_letter(col)].width = uniform_width

        # === Content Rows ===
        for demo_variable, cluster_data in demographics.items():
            start_data_row = ws_demos.max_row + 1  # start of this group's data rows

            cluster_numbers = list(cluster_data.keys())
            cluster_index = {name: i for i, name in enumerate(cluster_numbers)}

            value_groups = defaultdict(lambda: [""] * (num_clusters * 2))

            for cluster_name, values in cluster_data.items():
                cluster_idx = cluster_index[cluster_name]
                for item in values:
                    response_label = ", ".join(v.split(": ", 1)[-1] for v in item["values"])
                    value_groups[response_label][cluster_idx] = item["count"]
                    value_groups[response_label][cluster_idx + num_clusters] = item["percentage"]

            is_first = True
            for response_label, stats in sorted(value_groups.items()):
                group_label = f"{demo_variable}" if is_first else ""
                ws_demos.append([group_label, response_label] + stats)
                current_row = ws_demos.max_row
                if is_first:
                    ws_demos.cell(row=current_row, column=1).font = header_font
                    is_first = False

            end_data_row = ws_demos.max_row  # end of this group's data rows

            # === Color Percentage columns for this group only ===
            percentage_cols_start = 3 + num_clusters
            percentage_cols = range(percentage_cols_start, percentage_cols_start + num_clusters)

            for col_idx in percentage_cols:
                col_letter = get_column_letter(col_idx)
                range_str = f"{col_letter}{start_data_row}:{col_letter}{end_data_row}"

                color_scale_rule = ColorScaleRule(
                    start_type='min', start_color='F8696B',
                    mid_type='percentile', mid_value=50, mid_color='FFEB84',
                    end_type='max', end_color='63BE7B'
                )
                ws_demos.conditional_formatting.add(range_str, color_scale_rule)

            ws_demos.append([])  # spacer after group



    # === Apply consistent font to all cells ===
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.font.bold:
                    cell.font = Font(name=font_name, bold=True, size=cell.font.size)
                else:
                    cell.font = normal_font

    return wb

def create_respondent_workbook(workspace_id):
    all_scores = _get_all_scores(workspace_id)
    # === Config ===
    uniform_width = 18
    font_name = 'Mulish'
    header_font = Font(name=font_name, bold=True)
    normal_font = Font(name=font_name)


    # Map raw var -> cleaned var
    var_name_map = {item['var']: clean_var_name(item['var']) for p in all_scores for item in p['data']}
    cleaned_variables = sorted(set(var_name_map.values()))

    wb = Workbook()
    ws_scores = wb.active
    ws_scores.title = "Respondent Level Data"

    # Define headers (only Respondent ID + variables)
    scores_headers = ["Respondent ID"] + cleaned_variables
    ws_scores.append(scores_headers)

    # Style header row
    for col in range(1, len(scores_headers) + 1):
        ws_scores.cell(row=1, column=col).font = header_font
        ws_scores.column_dimensions[get_column_letter(col)].width = uniform_width

    # Append respondent rows (with variable scores)
    for participant in all_scores:
        pid = participant['participant_id']
        var_scores = {var_name_map[item['var']]: item['score'] for item in participant['data']}
        row = [pid] + [var_scores.get(var, '-') for var in cleaned_variables]
        ws_scores.append(row)

    # Apply consistent font to all cells
    for row in ws_scores.iter_rows():
        for cell in row:
            if cell.font.bold:
                cell.font = Font(name=font_name, bold=True, size=cell.font.size)
            else:
                cell.font = normal_font

    return wb

def plot_silhouette_scores(scores):
    # Prepare data
    n_clusters = [item["n_clusters"] for item in scores]
    silhouette_scores = [item["scores"] for item in scores]

    # Find highest score and its cluster count
    max_score = max(silhouette_scores)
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
    plt.tight_layout()

    # Save to a buffer
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    buf.seek(0)
    img_base64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()

    return img_base64