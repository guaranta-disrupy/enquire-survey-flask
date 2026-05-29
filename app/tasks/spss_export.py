from app.celery_app import celery_app
import pandas as pd
import json
import pyreadstat
import os
import re
import logging
from datetime import datetime
from app.db.sql import SessionLocal, SurveyWorkspace
from sqlalchemy.orm import Session
import pusher

def get_pusher_secret():
    pusher_secret_path = '/run/secrets/fluent_pusher_app_secret'
    if os.path.exists(pusher_secret_path):
        with open(pusher_secret_path, 'r') as secret_file:
            pusher_secret = secret_file.read().strip()
    else:
        pusher_secret = os.getenv('PUSHER_APP_SECRET')
    return pusher_secret

# Initialize Pusher client (Soketi-compatible)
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

# Only configure logging if not already configured (avoid conflicts with Celery)
if not logger.handlers:
    # Set up logger for containerized environment
    logger.setLevel(logging.INFO)
    
    # Create formatter
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # Always add console handler for containerized environment
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    # Try to add file handler if logs directory is writable
    try:
        today = datetime.today().strftime('%Y-%m-%d')
        log_dir = '/app/logs'  # Use absolute path in container
        os.makedirs(log_dir, exist_ok=True)
        
        file_handler = logging.FileHandler(f'{log_dir}/spss_export_{today}.log')
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        logger.info(f"File logging enabled: {log_dir}/spss_export_{today}.log")
    except (OSError, PermissionError) as e:
        # Fall back to console only if file logging fails
        logger.warning(f"Could not set up file logging: {e}. Using console logging only.")
    
    # Prevent propagation to root logger to avoid duplicate logs
    logger.propagate = False

def update_survey_workspace_spss_files(survey_workspace_id: int, spss_files: list):
    """
    Update SurveyWorkspace result field with SPSS file path
    """
    db_session = SessionLocal()
    try:
        # Get the survey workspace
        # workspace = db_session.query(SurveyWorkspace).filter(SurveyWorkspace.id == survey_workspace_id).first()
        workspace = db_session.get(SurveyWorkspace, survey_workspace_id)
        
        if not workspace:
            logger.error(f"SurveyWorkspace with ID {survey_workspace_id} not found")
            return False

        # Initialize result if it doesn't exist or is None
        if workspace.result is None:
            workspace.result = {}
        
        # Get a copy of the current result to work with
        result = workspace.result.copy()
        
        # Initialize spss_files array if it doesn't exist
        if 'spss_files' not in result:
            result['spss_files'] = []
            
        # Add the new SPSS file path to the array
        for file in spss_files:
            if file not in result['spss_files']:
                result['spss_files'].append(file)

        config = workspace.config.copy()
        config['status'] = {
            'id': 'completed',
            'label': 'Completed',
        }
        workspace.config = config
        
        # Assign the modified result back to trigger SQLAlchemy change detection
        workspace.result = result
        
        # Force SQLAlchemy to mark this column as modified
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(workspace, 'result')
        flag_modified(workspace, 'config')
        
        logger.info(f"Updated result: {result}")

        
        
        # Commit the changes
        db_session.commit()
        logger.info(f"Successfully updated SurveyWorkspace {survey_workspace_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error updating SurveyWorkspace {survey_workspace_id}: {str(e)}")
        # db_session.rollback()
        return False
    finally:
        db_session.close()

def sanitize_spss_name(name):
    """Sanitize variable names for SPSS compatibility"""
    # Convert to string first
    name = str(name)
    # Replace illegal characters with underscores
    # SPSS variable names can only contain letters, numbers, underscores, $, @, #
    # First character must be a letter
    # Replace all illegal characters with underscores
    name = re.sub(r'[^a-zA-Z0-9_$@#]', '', name)
    # Ensure first character is a letter (if it's not, prepend 'var_')
    if name and not name[0].isalpha():
        name = 'var_' + name
    # Truncate to 64 characters
    name = name[:64]
    # Ensure it's not empty
    if not name:
        name = 'unnamed_var'
    return name

@celery_app.task
def convert_csv_to_spss(generated_files, value_labels, survey_workspace_id):
    """
    generated_files: list of file paths
    value_labels: JSON string containing value labels
    export_id: export id
    """

    # Use the module-level logger instead of creating a new one
    logger.info(f"Starting convert_csv_to_spss task with {len(generated_files)} files")

    # Transform value_labels to pyreadstat format with SPSS limits (once for all files)
    logger.info(f"Processing value_labels: {type(value_labels)}")
    transformed_labels = {}
    success_count = 0
    column_names = {}
    
    if isinstance(value_labels, dict):
        for var_name, var_data in value_labels.items():
            # Sanitize and truncate variable name
            sanitized_var_name = sanitize_spss_name(var_name)

            column_names[sanitized_var_name] = var_data['title']

            if isinstance(var_data, dict) and 'values' in var_data:
                values = var_data['values']
                if isinstance(values, dict):
                    # Convert string keys to integers if they represent numbers
                    transformed_values = {}
                    for key, label in values.items():
                        try:
                            # Try to convert key to int
                            int_key = int(key)
                            # Sanitize and truncate label to 120 chars for SPSS
                            sanitized_label = str(label)[:120] if label else str(key)
                            transformed_values[int_key] = sanitized_label
                        except (ValueError, TypeError):
                            # Keep as string if not convertible
                            sanitized_label = str(label)[:120] if label else str(key)
                            transformed_values[key] = sanitized_label
                    transformed_labels[sanitized_var_name] = transformed_values
                elif isinstance(values, list):
                    # Handle list format like [0, 1] - create default labels
                    transformed_labels[sanitized_var_name] = {val: str(val) for val in values}
            else:
                # Handle case where var_data is not in expected format
                logger.warning(f"Unexpected format for variable {var_name}: {var_data}")
        
        logger.info(f"Transformed {len(transformed_labels)} variable labels for SPSS format")
        final_value_labels = transformed_labels
    else:
        logger.info("No value_labels transformation needed")
        final_value_labels = value_labels

    processed_files = []
    for i, file in enumerate(generated_files):
        logger.info(f"Processing file {i+1}/{len(generated_files)}: {file}")
        
        try:
            if isinstance(file, str):
                _files = json.loads(file)
            else:
                _files = file
            logger.info(f"Parsed file data: {_files}")
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse file JSON: {e}")
            continue
        
        if 'file_path' not in _files:
            logger.error(f"No file_path in parsed file data: {_files}")
            continue
        
        logger.info(f"Current working directory: {os.getcwd()}")
        
        # Handle path conversion for shared storage
        original_path = _files['file_path']
        if original_path.startswith('/app/storage/'):
            # Convert Laravel storage path to shared storage path
            file_path = original_path.replace('/app/storage/', '/shared/storage/')
        else:
            # Fallback for other paths
            file_path = original_path
            
        logger.info(f"Original path: {original_path}")
        logger.info(f"Converted path: {file_path}")
        
        output_filename = file_path.split('/')[-1]
        # Replace .csv extension with .sav for SPSS format
        if output_filename.lower().endswith('.csv'):
            output_filename = output_filename[:-4] + '.sav'
        elif not output_filename.lower().endswith('.sav'):
            output_filename = output_filename + '.sav'
        # Create output path in the same shared storage directory as input
        output_path = os.path.join(os.path.dirname(file_path), output_filename)
        logger.info(f"Output path: {output_path}")
        
        # Ensure output directory exists
        output_dir = os.path.dirname(output_path)
        os.makedirs(output_dir, exist_ok=True)
        logger.info(f"Created output directory: {output_dir}")

        # 1. Read CSV
        logger.info(f"Reading CSV file: {file_path}")
        if not os.path.exists(file_path):
            logger.error(f"CSV file does not exist: {file_path}")
            raise FileNotFoundError(f"CSV file not found: {file_path}")
            
        df = pd.read_csv(file_path)
        logger.info(f"CSV loaded successfully. Shape: {df.shape}")
        
        # Sanitize column names for SPSS compatibility
        original_columns = df.columns.tolist()
        df.columns = [sanitize_spss_name(col) for col in df.columns]
        # sanitized_columns = df.columns.tolist()
        
        # Log any columns that were changed
        # for orig, sanitized in zip(original_columns, sanitized_columns):
        #     if orig != sanitized:
        #         logger.warning(f"Sanitized column name: '{orig}' -> '{sanitized}'")

        # Save to SPSS using the pre-computed value labels
        logger.info(f"Saving to SPSS format: {output_path}")
        # df = pd.DataFrame({'restricted': [1023, 10], 'integer': [1, 2]})
        # formats = {'restricted':'restricted_integer', 'integer':'integer'}
        pyreadstat.write_sav(
            df,
            output_path,
            variable_value_labels=final_value_labels,
            column_labels=column_names,
            # variable_format=formats
        )
        logger.info("SPSS file saved successfully")
        success_count += 1
        
        # Update SurveyWorkspace with the new SPSS file path (filename only)
        if survey_workspace_id:
            filename = os.path.basename(output_path)
            processed_files.append(filename)
            # update_success = update_survey_workspace_spss_files(survey_workspace_id, filename)
            # if update_success:
            #     logger.info(f"Successfully updated SurveyWorkspace {survey_workspace_id} with SPSS file")

                
            # else:
            #     logger.error(f"Failed to update SurveyWorkspace {survey_workspace_id}")
        else:
            logger.warning("No survey_workspace_id provided, skipping database update")
        
        # return {"status": "done", "output": output_path}

    if success_count == len(generated_files):
        update_success = update_survey_workspace_spss_files(survey_workspace_id, processed_files)
        if update_success:
            pusher_client.trigger(
                f"private-analysis-workspace.{survey_workspace_id}",
                "analysis-report-progress",
                {
                    "id": "completed",
                    "label": "Export completed"
                }
            )