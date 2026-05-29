from app.celery_app import celery_app
from app.db.sql import SessionLocal, get_folder_by_id
from app.db.mongo import AnalysisRecord, AdvancedRawDataRecord, Record
from datetime import datetime, timezone
import numpy as np
import os
import requests
import pusher
import logging
from scipy.stats import zscore
import time
import traceback

def get_pusher_secret():
    pusher_secret_path = '/run/secrets/fluent_pusher_app_secret'
    if os.path.exists(pusher_secret_path):
        with open(pusher_secret_path, 'r') as secret_file:
            pusher_secret = secret_file.read().strip()
    else:
        pusher_secret = os.getenv('PUSHER_APP_SECRET')
    return pusher_secret

pusher_client = pusher.Pusher(
    app_id=os.getenv("PUSHER_APP_ID"),
    key=os.getenv("PUSHER_APP_KEY"),
    secret=get_pusher_secret(),
    cluster=os.getenv("PUSHER_APP_CLUSTER", "mt1"),
    host=os.getenv("PUSHER_HOST", "localhost"),
    port=int(os.getenv("PUSHER_PORT", 6001)),
    ssl=os.getenv("PUSHER_SCHEME", "http") == "https",
)

# Configure logging for this module
logger = logging.getLogger(__name__)
if not logger.handlers:
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    try:
        today = datetime.today().strftime('%Y-%m-%d')
        log_dir = '/app/logs'
        os.makedirs(log_dir, exist_ok=True)
        file_handler = logging.FileHandler(f'{log_dir}/compute_{today}.log')
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        logger.info(f"File logging enabled: {log_dir}/compute_{today}.log")
    except (OSError, PermissionError) as e:
        logger.warning(f"Could not set up file logging: {e}. Using console logging only.")
    logger.propagate = False

@celery_app.task
def compute_raw_data(survey_id, survey_code, custom_variable_list):
    db = SessionLocal()
    try:
        # Validate inputs
        if not survey_id:
            raise ValueError("survey_id is required")
        if not survey_code:
            raise ValueError("survey_code is required")
        
        # Clean survey_code - remove quotes and whitespace
        if isinstance(survey_code, str):
            survey_code = survey_code.strip().strip('"').strip("'")
        
        # Convert survey_id to int if needed
        if isinstance(survey_id, str):
            survey_id = int(survey_id)
        
        # Clean and convert custom_variable_list to set for O(1) lookup
        # Remove quotes and whitespace from variable names
        cleaned_variables = []
        for var in custom_variable_list:
            if isinstance(var, str):
                # Remove surrounding quotes and whitespace
                cleaned_var = var.strip().strip('"').strip("'")
                if cleaned_var:
                    cleaned_variables.append(cleaned_var)
            else:
                cleaned_variables.append(var)
        
        custom_variables_set = set(cleaned_variables)
        logger.info(f"Processing survey_id={survey_id}, survey_code='{survey_code}', {len(cleaned_variables)} custom variables: {cleaned_variables}")
        
        # Optimize database queries - fetch only needed fields and filter at database level
        base_records = list(Record.find_completed_records(
            survey_code,
            {"participant_id": 1, "url_data": 1}
        ))
        logger.info(f"Found {len(base_records)} completed base records with url_data")
        
        # Debug: Show sample of what we found
        if base_records:
            sample_record = base_records[0]
            sample_url_data = sample_record.get('url_data', {})
            available_vars = list(sample_url_data.keys())[:10]  # First 10 variables
            logger.info(f"Sample available variables in url_data: {available_vars}")
            logger.info(f"Looking for variables: {list(custom_variables_set)}")
            
            # Check if any of our target variables exist
            matching_vars = [var for var in custom_variables_set if var in sample_url_data]
            logger.info(f"Found matching variables: {matching_vars}")
        else:
            logger.warning("No base records found - this might indicate:")
            logger.warning("1. No records with status='cp' for this survey_code")
            logger.warning("2. No records with url_data field")
            logger.warning("3. Wrong survey_code provided")
            
            # Debug: Check if there are any records at all for this survey_code
            all_records_count = Record.get_collection().count_documents({"survey_code": survey_code})
            logger.info(f"Total records for survey_code '{survey_code}': {all_records_count}")
            
            if all_records_count > 0:
                # Check status distribution
                status_pipeline = [
                    {"$match": {"survey_code": survey_code}},
                    {"$group": {"_id": "$status", "count": {"$sum": 1}}}
                ]
                status_counts = list(Record.get_collection().aggregate(status_pipeline))
                logger.info(f"Status distribution: {status_counts}")
                
                # Check if any have url_data
                url_data_count = Record.get_collection().count_documents({
                    "survey_code": survey_code,
                    "url_data": {"$exists": True, "$ne": None}
                })
                logger.info(f"Records with url_data: {url_data_count}")
        
        # Optimize analysis records query
        analysis_records = list(AnalysisRecord.find(
            {"survey_id": survey_id},
            {"participant_id": 1, "survey_id": 1, "data": 1}
        ))
        logger.info(f"Found {len(analysis_records)} AnalysisRecord(s) for survey_id={survey_id}")
        
        # Debug: Show sample analysis record structure
        if analysis_records:
            sample_analysis = analysis_records[0]
            logger.info(f"Sample analysis record structure: {list(sample_analysis.keys())}")
            if 'data' in sample_analysis:
                logger.info(f"Sample data structure: {type(sample_analysis['data'])}")
                if isinstance(sample_analysis['data'], list) and sample_analysis['data']:
                    sample_data_item = sample_analysis['data'][0]
                    logger.info(f"Sample data item keys: {list(sample_data_item.keys()) if isinstance(sample_data_item, dict) else 'Not a dict'}")
                    if isinstance(sample_data_item, dict) and 'responses' in sample_data_item:
                        responses = sample_data_item['responses']
                        logger.info(f"Sample responses type: {type(responses)}, length: {len(responses) if isinstance(responses, list) else 'N/A'}")
                        if isinstance(responses, list) and responses:
                            sample_response = responses[0]
                            logger.info(f"Sample response keys: {list(sample_response.keys()) if isinstance(sample_response, dict) else 'Not a dict'}")
                            if isinstance(sample_response, dict):
                                sample_var = sample_response.get('variable')
                                logger.info(f"Sample variable: '{sample_var}', in custom_variables_set: {sample_var in custom_variables_set if sample_var else False}")
                                
                                # Show more sample variables to help debug
                                if len(responses) > 1:
                                    sample_vars = [resp.get('variable') for resp in responses[:10] if isinstance(resp, dict)]
                                    logger.info(f"First 10 variables in analysis record: {sample_vars}")
                                    
                                    # Check if any of our target variables exist
                                    matching_analysis_vars = [var for var in sample_vars if var in custom_variables_set]
                                    logger.info(f"Matching analysis variables: {matching_analysis_vars}")
        else:
            logger.warning(f"No AnalysisRecord found for survey_id={survey_id}")
            # Check if there are any AnalysisRecord at all
            total_analysis_count = AnalysisRecord.get_collection().count_documents({})
            logger.info(f"Total AnalysisRecord count in database: {total_analysis_count}")
            
            if total_analysis_count > 0:
                # Check survey_id distribution
                survey_pipeline = [
                    {"$group": {"_id": "$survey_id", "count": {"$sum": 1}}}
                ]
                survey_counts = list(AnalysisRecord.get_collection().aggregate(survey_pipeline))
                logger.info(f"AnalysisRecord survey_id distribution: {survey_counts}")
        
        # Early return if no records
        if not base_records and not analysis_records:
            logger.warning(f"No records found for survey_id={survey_id}")
            return {'message': f'No analysis or base records found for survey {survey_id}.'}
        
        # Process base records more efficiently
        base_response_data = []
        if base_records:
            for base_record in base_records:
                participant_id = base_record.get('participant_id')
                url_data = base_record.get('url_data', {})
                
                if not participant_id or not url_data:
                    continue
                
                # Optimize response extraction with set intersection
                response_dict = {}
                for key, value in url_data.items():
                    if key in custom_variables_set and value is not None and value != '':
                        # Optimize type conversion
                        if isinstance(value, str):
                            # Handle empty strings
                            if value.strip() == '':
                                continue
                            # Try integer conversion first
                            if value.isdigit():
                                response_dict[key] = int(value)
                            else:
                                try:
                                    # Try float conversion
                                    float_val = float(value)
                                    response_dict[key] = float_val
                                except ValueError:
                                    # Keep as string if conversion fails
                                    response_dict[key] = value
                        elif isinstance(value, (int, float)):
                            response_dict[key] = value
                        else:
                            # Handle other types (bool, etc.)
                            response_dict[key] = value
                
                if response_dict:
                    base_response_data.append({
                        'participant_id': participant_id,
                        'survey_id': survey_id,
                        'responses': response_dict
                    })
        
        logger.info(f"Processed {len(base_response_data)} base record responses")
        
        # Combine records
        all_records = analysis_records + base_response_data
        
        # Optimize data processing with vectorized operations
        all_variables = set()
        participant_data = {}  # participant_id -> {variable: [score, brc, minmax_rt, value]}
        
        # Process analysis records
        analysis_processed_count = 0
        for rec in analysis_records:
            participant_id = rec.get('participant_id')
            if not participant_id:
                logger.debug(f"Skipping analysis record without participant_id: {rec.get('_id')}")
                continue
                
            if participant_id not in participant_data:
                participant_data[participant_id] = {}
            
            if 'data' in rec and isinstance(rec['data'], list):
                for data_item in rec['data']:
                    if 'responses' in data_item and isinstance(data_item['responses'], list):
                        for resp in data_item['responses']:
                            variable = resp.get('variable')
                            if not variable:
                                continue
                                
                            analysis_processed_count += 1
                            score = resp.get('score')
                            brc = resp.get('brc')
                            minmax_rt = resp.get('minmax_rt')
                            value = resp.get('value')
                            
                            # Optimize score conversion
                            if score is None:
                                score_converted = None
                            elif isinstance(score, str):
                                try:
                                    score_converted = float(score)
                                except ValueError:
                                    score_converted = None
                            else:
                                score_converted = score
                            
                            if isinstance(score_converted, (int, float)) and not isinstance(score_converted, bool):
                                participant_data[participant_id][variable] = [score_converted, brc, minmax_rt, value]
                                all_variables.add(variable)
                            elif score_converted is None:
                                participant_data[participant_id][variable] = [None, None, None, None]
                                all_variables.add(variable)
        
        # Get all unique variables from analysis records for debugging
        all_analysis_variables = set()
        for rec in analysis_records:
            if 'data' in rec and isinstance(rec['data'], list):
                for data_item in rec['data']:
                    if 'responses' in data_item and isinstance(data_item['responses'], list):
                        for resp in data_item['responses']:
                            variable = resp.get('variable')
                            if variable:
                                all_analysis_variables.add(variable)
        
        logger.info(f"Analysis records processing summary:")
        logger.info(f"  - Found {len(analysis_records)} analysis records")
        logger.info(f"  - Processed {analysis_processed_count} analysis responses (ALL variables, no filtering)")
        logger.info(f"  - Total unique variables in analysis records: {len(all_analysis_variables)}")
        logger.info(f"  - Sample analysis variables: {sorted(list(all_analysis_variables))[:20]}")
        
        # Process base records
        for rec in base_response_data:
            participant_id = rec.get('participant_id')
            if not participant_id:
                continue
                
            if participant_id not in participant_data:
                participant_data[participant_id] = {}
            
            if 'responses' in rec and isinstance(rec['responses'], dict):
                for variable, value in rec['responses'].items():
                    # Optimize value conversion
                    if value is None:
                        score_converted = None
                    elif isinstance(value, str):
                        try:
                            score_converted = float(value)
                        except ValueError:
                            score_converted = None
                    else:
                        score_converted = value
                    
                    if isinstance(score_converted, (int, float)) and not isinstance(score_converted, bool):
                        participant_data[participant_id][variable] = [score_converted, None, None, value]
                        all_variables.add(variable)
                    elif score_converted is None:
                        participant_data[participant_id][variable] = [None, None, None, None]
                        all_variables.add(variable)
        
        # Convert to sorted list for consistent ordering
        all_variables = sorted(all_variables)
        participant_ids = sorted(participant_data.keys())
        
        logger.info(f"Final processing summary:")
        logger.info(f"  - Analysis records: ALL variables processed (no filtering)")
        logger.info(f"  - Base records: filtered by custom_variable_list: {list(custom_variables_set)}")
        logger.info(f"  - Total variables to process: {len(all_variables)}")
        logger.info(f"  - Variables: {all_variables}")
        
        # Build score matrix more efficiently
        n_participants = len(participant_ids)
        n_variables = len(all_variables)
        
        if n_participants == 0 or n_variables == 0:
            logger.warning("No valid data to process")
            return {'message': 'No valid data found to process.'}
        
        # Pre-allocate numpy array for better performance
        score_matrix = np.full((n_participants, n_variables), np.nan, dtype=np.float64)
        
        # Fill matrix efficiently
        for p_idx, participant_id in enumerate(participant_ids):
            data_dict = participant_data[participant_id]
            for v_idx, variable in enumerate(all_variables):
                value = data_dict.get(variable, np.nan)
                if isinstance(value, list) and len(value) > 0:
                    score_matrix[p_idx, v_idx] = value[0]  # First element is the score
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    score_matrix[p_idx, v_idx] = value
        
        # Compute z-scores efficiently with better error handling
        try:
            z_matrix = zscore(score_matrix, axis=0, nan_policy='omit')
        except Exception as e:
            logger.error(f"Error computing z-scores: {e}")
            # Fallback: create identity matrix if z-score computation fails
            z_matrix = np.zeros_like(score_matrix)
            logger.warning("Using zero matrix as fallback for z-scores")
        
        # Prepare records for batch insertion
        records_to_insert = []
        for p_idx, participant_id in enumerate(participant_ids):
            data_dict = participant_data[participant_id]
            
            # Build raw_scores dict efficiently
            raw_scores = {}
            z_scores = {}
            
            for v_idx, variable in enumerate(all_variables):
                value = data_dict.get(variable)
                if value is not None:
                    raw_scores[variable] = value
                
                z_score = z_matrix[p_idx, v_idx]
                if not np.isnan(z_score):
                    z_scores[variable] = float(z_score)
            
            records_to_insert.append({
                "participant_id": participant_id,
                "survey_id": survey_id,
                "raw_scores": raw_scores,
                "z_scores": z_scores
            })
        
        logger.info(f"Prepared {len(records_to_insert)} records for batch insertion")
        
        # Batch database operations
        successful_inserts = 0
        failed_inserts = 0
        updated_records = 0
        
        # Clear existing records in batch
        try:
            delete_result = AdvancedRawDataRecord.get_collection().delete_many({"survey_id": survey_id})
            logger.info(f"Deleted {delete_result.deleted_count} existing advanced_raw_data records for survey_id={survey_id}")
        except Exception as e:
            logger.error(f"Failed to delete existing advanced_raw_data records: {e}")
        
        # Batch insert records
        if records_to_insert:
            try:
                # Ensure unique index exists before batch insert
                AdvancedRawDataRecord.create_unique_index()
                
                # Use bulk operations for better performance
                collection = AdvancedRawDataRecord.get_collection()
                result = collection.insert_many(records_to_insert, ordered=False)
                successful_inserts = len(result.inserted_ids)
                logger.info(f"Batch inserted {successful_inserts} records")
            except Exception as e:
                logger.error(f"Batch insert failed, falling back to individual inserts: {e}")
                # Fallback to individual inserts
                for record in records_to_insert:
                    try:
                        # Validate record before insertion
                        if not record.get('participant_id') or not record.get('survey_id'):
                            failed_inserts += 1
                            logger.error(f"Invalid record missing required fields: {record}")
                            continue
                            
                        result = AdvancedRawDataRecord.insert_or_update(record)
                        if isinstance(result, dict) and result.get("updated"):
                            updated_records += 1
                        elif hasattr(result, 'inserted_id') and result.inserted_id:
                            successful_inserts += 1
                        else:
                            failed_inserts += 1
                    except Exception as insert_error:
                        failed_inserts += 1
                        logger.error(f"Failed to insert record for participant_id={record.get('participant_id')}: {insert_error}")
        
        logger.info(f"Insertion summary: {successful_inserts} inserted, {updated_records} updated, {failed_inserts} failed")
        
        # Send notification
        try:
            pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data', {
                'message': f'Raw data computation complete for survey {survey_id}: {successful_inserts} records inserted, {updated_records} updated, {failed_inserts} failed.'
            })
            logger.info(f"Sent Pusher event to private-raw-data.{survey_id}")
        except Exception as e:
            logger.error(f"Failed to send Pusher event for survey_id {survey_id}: {e}")
        
        return {
            'message': f'Raw data computation complete. {successful_inserts} records inserted, {updated_records} updated, {failed_inserts} failed.',
            'successful_inserts': successful_inserts,
            'updated_records': updated_records,
            'failed_inserts': failed_inserts,
            'total_records': len(records_to_insert)
        }
        
    except Exception as e:
        error_msg = f"Error in compute_raw_data: {e}"
        logger.error(error_msg)
        logger.error(f"Traceback: {traceback.format_exc()}")
        
        # Try to send error notification to frontend
        try:
            pusher_client.trigger(f'private-raw-data.{survey_id}', 'compute-raw-data-error', {
                'message': f'Error in raw data computation for survey {survey_id}: {str(e)}',
                'error_type': type(e).__name__
            })
        except Exception as pusher_error:
            logger.error(f"Failed to send error Pusher event: {pusher_error}")
        
        # Return error response instead of raising to prevent Celery retry loops
        return {
            'error': True,
            'message': error_msg,
            'survey_id': survey_id,
            'error_type': type(e).__name__
        }
    finally:
        db.close()
