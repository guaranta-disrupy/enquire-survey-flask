#!/usr/bin/env python3
"""
Script to create unique indexes for MongoDB collections.
This can be run manually to ensure indexes are created properly.
"""

import os
import sys
from datetime import datetime

# Add the app directory to the Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app.db.mongo import AdvancedRawDataRecord

def create_indexes():
    """Create all necessary indexes for the application"""
    print(f"🔄 Starting index creation at {datetime.now()}")
    
    try:
        # Create unique index for AdvancedRawDataRecord
        AdvancedRawDataRecord.create_unique_index()
        print("✅ Successfully created AdvancedRawDataRecord unique index")
        
        # Add more indexes here as needed
        # Example: OtherRecord.create_unique_index()
        
        print("✅ All indexes created successfully")
        return True
        
    except Exception as e:
        print(f"❌ Error creating indexes: {e}")
        return False

if __name__ == "__main__":
    success = create_indexes()
    sys.exit(0 if success else 1)
