"""
Customer Support Agent API

This is the main API server for the customer support agent. It provides
REST endpoints to interact with Salesforce data.

Current Endpoints:
- GET /health - Health check
- GET /api/records/<sobject_type>/<record_id> - Retrieve a single Salesforce record
"""

import os
from flask import Flask, jsonify
from dotenv import load_dotenv
from helpers.salesforce_client import SalesforceClient
from helpers.logger import setup_logger

# Load environment variables
load_dotenv()

# Setup logger
logger = setup_logger(__name__)

# Initialize Flask app
app = Flask(__name__)

# ============================================================================
# Global Salesforce Client (initialized once at startup)
# ============================================================================
salesforce_client = None


def initialize_salesforce_client():
    """
    Initialize the Salesforce client with credentials from environment variables.
    
    This function runs once at app startup to establish the Salesforce connection
    and authenticate using JWT OAuth flow.
    
    Returns:
        SalesforceClient: Authenticated Salesforce client ready for API calls
    
    Raises:
        ValueError: If required environment variables are missing
    """
    global salesforce_client
    
    logger.info("Initializing Salesforce client...")
    
    try:
        # Create client with credentials from environment
        client = SalesforceClient()
        
        # Authenticate with Salesforce
        client.authenticate()
        
        logger.info("Salesforce client initialized successfully")
        return client
        
    except Exception as e:
        logger.error(f"Failed to initialize Salesforce client: {e}")
        raise


@app.route('/health', methods=['GET'])
def health_check():
    """
    Health check endpoint to verify API is running.
    
    This is a simple endpoint that returns the status of the API without
    requiring Salesforce authentication.
    
    Returns:
        JSON: {'status': 'healthy'} with HTTP 200
    """
    logger.info("Health check called")
    return jsonify({
        'status': 'healthy',
        'message': 'Customer Support Agent API is running'
    }), 200


@app.route('/api/records/<sobject_type>/<record_id>', methods=['GET'])
def get_record(sobject_type, record_id):
    """
    Retrieve a single Salesforce record by ID.
    
    This endpoint fetches a record from Salesforce and returns all its fields
    as JSON. It handles authentication, validation, and error responses.
    
    Flow:
    1. Validate that sobject_type and record_id are provided and non-empty
    2. Call SalesforceClient.get_record() to fetch from Salesforce API
    3. Return record data as JSON if successful
    4. Return error details if request fails
    
    URL Parameters:
    - sobject_type (str): Salesforce object type (Account, Contact, Case, etc.)
    - record_id (str): The unique Salesforce record ID
    
    Returns on Success (HTTP 200):
        {
            'success': true,
            'data': {
                'Id': '0011700000IZ3OAAW',
                'Name': 'Company Name',
                'Phone': '(555) 123-4567',
                ...all record fields...
            }
        }
    
    Returns on Error (HTTP 4xx/5xx):
        {
            'success': false,
            'error': 'Error message describing what went wrong'
        }
    
    Error Codes:
    - 400 Bad Request: Missing or invalid parameters
    - 401 Unauthorized: Salesforce authentication failed
    - 404 Not Found: Record ID doesn't exist in Salesforce
    - 500 Internal Server Error: API error
    """
    # ========================================================================
    # Step 1: Validate input parameters
    # ========================================================================
    
    # Check if sobject_type is provided and not empty
    if not sobject_type or not sobject_type.strip():
        logger.warning("get_record called with empty sobject_type")
        return jsonify({
            'success': False,
            'error': 'sobject_type is required and cannot be empty'
        }), 400
    
    # Check if record_id is provided and not empty
    if not record_id or not record_id.strip():
        logger.warning("get_record called with empty record_id")
        return jsonify({
            'success': False,
            'error': 'record_id is required and cannot be empty'
        }), 400
    
    # ========================================================================
    # Step 2: Attempt to fetch record from Salesforce
    # ========================================================================
    try:
        # Sanitize inputs (remove leading/trailing whitespace)
        sobject_type = sobject_type.strip()
        record_id = record_id.strip()
        
        logger.info(f"Fetching {sobject_type} record: {record_id}")
        
        # Call Salesforce client to retrieve the record
        record_data = salesforce_client.get_record(sobject_type, record_id)
        
        logger.info(f"Successfully retrieved {sobject_type}: {record_id}")
        
        # ====================================================================
        # Step 3: Return successful response
        # ====================================================================
        return jsonify({
            'success': True,
            'data': record_data
        }), 200
    
    except ValueError as e:
        # ====================================================================
        # Handle validation errors (missing config, invalid parameters)
        # ====================================================================
        logger.error(f"Validation error: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 400
    
    except Exception as e:
        # ====================================================================
        # Handle all other errors (network, Salesforce API, etc.)
        # ====================================================================
        error_msg = str(e)
        
        # Check if it's a 404 (record not found)
        if "404" in error_msg:
            logger.warning(f"Record not found: {record_id}")
            return jsonify({
                'success': False,
                'error': f'Record {record_id} not found in {sobject_type}'
            }), 404
        
        # Check if it's a 401/403 (unauthorized)
        elif "401" in error_msg or "403" in error_msg:
            logger.error(f"Authentication error: {e}")
            return jsonify({
                'success': False,
                'error': 'Salesforce authentication failed. Please check credentials.'
            }), 401
        
        # Generic error
        else:
            logger.error(f"Error retrieving record: {e}")
            return jsonify({
                'success': False,
                'error': f'Failed to retrieve record: {error_msg}'
            }), 500


@app.errorhandler(404)
def not_found(error):
    """Handle 404 errors for invalid endpoints."""
    return jsonify({
        'success': False,
        'error': 'Endpoint not found'
    }), 404


@app.errorhandler(500)
def internal_error(error):
    """Handle 500 errors for server errors."""
    logger.error(f"Internal server error: {error}")
    return jsonify({
        'success': False,
        'error': 'Internal server error'
    }), 500


if __name__ == "__main__":
    # ========================================================================
    # Startup: Validate environment and initialize Salesforce client
    # ========================================================================
    
    print("\n=== Customer Support Agent API ===\n")
    
    # Validate required environment variables
    CONSUMER_KEY = os.getenv('SALESFORCE_CONSUMER_KEY')
    SUBJECT_EMAIL = os.getenv('SALESFORCE_SUBJECT_EMAIL')
    INSTANCE_URL = os.getenv('SALESFORCE_INSTANCE_URL')
    PRIVATE_KEY_PATH = os.getenv('SALESFORCE_PRIVATE_KEY_PATH')
    
    print("Environment Configuration:")
    print(f"  Consumer Key: {'✓ Set' if CONSUMER_KEY else '✗ Missing'}")
    print(f"  Subject Email: {'✓ Set' if SUBJECT_EMAIL else '✗ Missing'}")
    print(f"  Instance URL: {'✓ Set' if INSTANCE_URL else '✗ Missing'}")
    print(f"  Private Key: {'✓ Set' if PRIVATE_KEY_PATH else '✗ Using default (server.key)'}")
    
    # Exit if required variables are missing
    if not CONSUMER_KEY or not SUBJECT_EMAIL or not INSTANCE_URL:
        print("\n✗ Error: Missing required environment variables!")
        print("\nRequired variables:")
        print("  export SALESFORCE_CONSUMER_KEY=<your_consumer_key>")
        print("  export SALESFORCE_SUBJECT_EMAIL=<your_email>")
        print("  export SALESFORCE_INSTANCE_URL=<your_instance_url>")
        exit(1)
    
    # Initialize Salesforce client
    try:
        print("\nInitializing Salesforce client...")
        salesforce_client = initialize_salesforce_client()
        print("✓ Salesforce client ready!\n")
    except Exception as e:
        print(f"\n✗ Failed to initialize: {e}")
        exit(1)
    
    # Start Flask server
    print("Starting API server...")
    print("  URL: http://localhost:5000")
    print("  Health Check: http://localhost:5000/health")
    print("  Get Record: http://localhost:5000/api/records/<object_type>/<record_id>\n")
    
    app.run(debug=False, host='0.0.0.0', port=5000)