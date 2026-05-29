from pymongo import MongoClient
from datetime import datetime
from bson import ObjectId
import os

# ==== Environment Variable Helpers ====

def get_env_or_fail(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {key}")
    return value

# ==== Lazy MongoDB DB Connection ====

def get_mongo_password():
    mongo_password_secret_path = '/run/secrets/fluent_mongodb_password'
    if os.path.exists(mongo_password_secret_path):
        with open(mongo_password_secret_path, 'r') as secret_file:
            mongo_password = secret_file.read().strip()
    else:
        mongo_password = os.getenv('MONGODB_PASSWORD')

    return mongo_password

_cached_db = None

def get_mongo_db():
    global _cached_db
    if _cached_db is None:
        mongo_user = get_env_or_fail('MONGODB_USERNAME')
        mongo_pass = get_mongo_password()
        mongo_host = get_env_or_fail('MONGODB_URI').replace('mongodb://', '')
        mongo_db   = get_env_or_fail('MONGODB_DATABASE')

        mongo_uri = f"mongodb://{mongo_user}:{mongo_pass}@{mongo_host}/{mongo_db}?authSource=admin"
        try:
            _cached_db = MongoClient(mongo_uri)[mongo_db]
        except Exception as e:
            print(f"❌ MongoDB connection failed: {e}")
            raise
    return _cached_db

# ==== Base Model Template ====

class BaseMongoModel:
    collection_name = None  # Override in subclass

    @classmethod
    def get_collection(cls):
        return get_mongo_db()[cls.collection_name]

    @classmethod
    def find(cls, query=None, projection=None, sort=None, limit=0, skip=0):
        cursor = cls.get_collection().find(query or {}, projection)

        if sort:
            cursor = cursor.sort(sort)
        if skip:
            cursor = cursor.skip(skip)
        if limit:
            cursor = cursor.limit(limit)

        return cursor

    @classmethod
    def find_one(cls, query, projection=None):
        return cls.get_collection().find_one(query, projection)

    @classmethod
    def insert(cls, data):
        data['created_at'] = datetime.utcnow()
        data['updated_at'] = datetime.utcnow()
        return cls.get_collection().insert_one(data)

    @classmethod
    def update(cls, record_id, data):
        data['updated_at'] = datetime.utcnow()
        return cls.get_collection().update_one(
            {'_id': ObjectId(record_id)},
            {'$set': data}
        )

    @classmethod
    def delete(cls, record_id):
        return cls.get_collection().delete_one({'_id': ObjectId(record_id)})

# ==== Concrete Models ====

class AnalysisRecord(BaseMongoModel):
    collection_name = 'analysis_records'

    @classmethod
    def find_in_chunks(cls, base_query=None, projection=None, chunk_size=1000, sort_field="_id"):
        query = base_query.copy() if base_query else {}
        last_id = None

        while True:
            chunk_query = query.copy()
            if last_id:
                chunk_query["_id"] = {"$gt": last_id}

            cursor = cls.get_collection().find(chunk_query, projection).sort(sort_field, 1).limit(chunk_size)
            try:
                docs = list(cursor)
                if not docs:
                    break

                for doc in docs:
                    yield doc

                last_id = docs[-1]["_id"]
            finally:
                cursor.close()

class ZScoreRecord(BaseMongoModel):
    collection_name = 'z_score_records'

class RawScoreRecord(BaseMongoModel):
    collection_name = 'raw_score_records'

class DemographicRecord(BaseMongoModel):
    collection_name = 'demographic_records'

class PathScore(BaseMongoModel):
    collection_name = 'path_scores'

class AdvancedRawDataRecord(BaseMongoModel):
    collection_name = 'advanced_raw_data'
    
    @classmethod
    def create_unique_index(cls):
        """Create a unique compound index on survey_id and participant_id to prevent duplicates"""
        try:
            collection = cls.get_collection()
            
            # Check if index already exists
            existing_indexes = collection.list_indexes()
            index_name = "survey_participant_unique"
            
            for index in existing_indexes:
                if index.get('name') == index_name:
                    print(f"✅ Index '{index_name}' already exists on {cls.collection_name}")
                    return True
            
            # Create a unique compound index on survey_id and participant_id
            collection.create_index(
                [("survey_id", 1), ("participant_id", 1)], 
                unique=True,
                name=index_name
            )
            print(f"✅ Created unique index '{index_name}' on {cls.collection_name} for survey_id + participant_id")
            return True
            
        except Exception as e:
            if "already exists" in str(e).lower():
                print(f"✅ Index already exists on {cls.collection_name}")
                return True
            else:
                print(f"⚠️  Index creation failed for {cls.collection_name}: {e}")
                return False
    
    @classmethod
    def insert_or_update(cls, data):
        """Insert a record or update if it already exists (based on survey_id + participant_id)"""
        try:
            # Try to insert first
            return cls.insert(data)
        except Exception as e:
            # If it's a duplicate key error, try to update instead
            if "duplicate key error" in str(e).lower() or "duplicate key" in str(e).lower():
                try:
                    # Find existing record and update it
                    existing = cls.find_one({
                        "survey_id": data.get("survey_id"),
                        "participant_id": data.get("participant_id")
                    })
                    if existing:
                        # Create update data without _id field to avoid immutable field error
                        update_data = data.copy()
                        update_data.pop('_id', None)  # Remove _id if it exists
                        update_data['updated_at'] = datetime.utcnow()
                        
                        result = cls.get_collection().update_one(
                            {"_id": existing["_id"]},
                            {"$set": update_data}
                        )
                        if result.modified_count > 0:
                            print(f"✅ Updated existing record for survey_id={data.get('survey_id')}, participant_id={data.get('participant_id')}")
                            return {"updated": True, "id": existing["_id"]}
                except Exception as update_error:
                    print(f"❌ Failed to update existing record: {update_error}")
            # Re-raise the original error if it's not a duplicate key error
            raise e

class BrandScoreRecord(BaseMongoModel):
    collection_name = 'brand_scores'

class Record(BaseMongoModel):
    collection_name = 'records'
    
    # Expected fields based on actual MongoDB record structure
    expected_fields = {
        '_id': 'ObjectId',
        'participant_id': str,
        'test_id': bool,
        'survey_code': str,
        'part': str,  # JSON string containing part information
        'links_list': str,  # JSON string containing array of URLs
        'links_status': str,  # JSON string containing link status information
        'status': str,  # e.g., 'cp' for completed
        'url_data': dict,  # Main survey response data
        'participant_data': dict,  # IP, browser, device info
        'recruiter_data': dict,  # Panel provider info
        'deleted_at': 'datetime_or_null',
        'created_at': datetime,
        'updated_at': datetime
    }
    
    @classmethod
    def find_by_survey_code(cls, survey_code, status=None, projection=None):
        """Find records by survey_code with optional status filter"""
        query = {"survey_code": survey_code}
        if status:
            query["status"] = status
        return cls.find(query, projection)
    
    @classmethod
    def find_by_participant_id(cls, participant_id, projection=None):
        """Find records by participant_id"""
        return cls.find({"participant_id": participant_id}, projection)
    
    @classmethod
    def find_completed_records(cls, survey_code, projection=None):
        """Find completed records (status='cp') with url_data"""
        return cls.find(
            {
                "survey_code": survey_code, 
                "status": "cp", 
                "url_data": {"$exists": True, "$ne": None}
            }, 
            projection
        )
    
    @classmethod
    def validate_record_data(cls, data):
        """Validate that record data contains expected fields"""
        required_fields = ['survey_code', 'participant_id', 'status']
        missing_fields = [field for field in required_fields if field not in data]
        if missing_fields:
            raise ValueError(f"Missing required fields: {missing_fields}")
        return True
    
    @classmethod
    def find_by_status(cls, status, projection=None):
        """Find records by status (e.g., 'cp' for completed)"""
        return cls.find({"status": status}, projection)
    
    @classmethod
    def find_with_url_data(cls, survey_code=None, projection=None):
        """Find records that have url_data field"""
        query = {"url_data": {"$exists": True, "$ne": None}}
        if survey_code:
            query["survey_code"] = survey_code
        return cls.find(query, projection)
    
    @classmethod
    def find_test_records(cls, is_test=True, projection=None):
        """Find test or non-test records"""
        return cls.find({"test_id": is_test}, projection)
    
    @classmethod
    def get_url_data_variables(cls, survey_code, custom_variables=None):
        """Get all unique variables from url_data for a survey"""
        query = {"survey_code": survey_code, "url_data": {"$exists": True, "$ne": None}}
        projection = {"url_data": 1}
        
        variables = set()
        for record in cls.find(query, projection):
            url_data = record.get('url_data', {})
            for key in url_data.keys():
                if key != '_id' and (custom_variables is None or key in custom_variables):
                    variables.add(key)
        
        return sorted(list(variables))