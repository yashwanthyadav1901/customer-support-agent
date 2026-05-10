"""
Salesforce JWT OAuth Authentication Module

This module handles the JWT (JSON Web Token) based OAuth 2.0 flow to authenticate
with Salesforce using a private key and consumer key. This is the foundation for
all Salesforce API calls.

Required Environment Variables:
- SALESFORCE_CONSUMER_KEY: OAuth consumer key from your Salesforce Connected App
- SALESFORCE_SUBJECT_EMAIL: Email address for the JWT subject (typically service account email)
- SALESFORCE_PRIVATE_KEY_PATH: Path to the RSA private key file (default: server.key)
"""

import jwt
import requests
import time
import os
from pathlib import Path
from dotenv import load_dotenv
from helpers.logger import setup_logger

load_dotenv()

# Setup logger for this module
logger = setup_logger(__name__)


def get_salesforce_access_token(
    consumer_key: str,
    subject_email: str,
    private_key_path: str = 'server.key',
    salesforce_url: str = "https://login.salesforce.com",
    token_expiry: int = 300
) -> str:
    """
    Exchange a JWT (JSON Web Token) for a Salesforce access token.
    
    This function implements the JWT Bearer flow, which is a secure way to authenticate
    with Salesforce without storing passwords. It requires a private key and consumer key
    from your Salesforce Connected App.
    
    Flow:
    1. Load the private RSA key from disk
    2. Create a JWT payload with issuer, subject, audience, and expiration
    3. Sign the JWT with the private key using RS256 algorithm
    4. Send the signed JWT to Salesforce OAuth endpoint
    5. Receive and return the access token
    
    Args:
        consumer_key (str): OAuth consumer key from your Salesforce Connected App
        subject_email (str): Email address used for the JWT subject (usually service account)
        private_key_path (str): Path to the private key file (default: 'server.key')
        salesforce_url (str): Salesforce login URL (default: 'https://login.salesforce.com')
        token_expiry (int): Token expiration time in seconds (default: 300 seconds)
    
    Returns:
        str: Valid Salesforce access token that can be used for API calls
    
    Raises:
        ValueError: If required parameters are missing or invalid
        FileNotFoundError: If private key file doesn't exist
        requests.RequestException: If HTTP request to Salesforce fails
        Exception: If JWT encoding or response parsing fails
    """
    # ============================================================================
    # Step 1: Validate all required inputs before proceeding
    # ============================================================================
    logger.info(f"Starting authentication process for {subject_email}")
    
    if not consumer_key or consumer_key == "YOUR_CONSUMER_KEY":
        error_msg = "consumer_key must be set (not placeholder)"
        logger.error(error_msg)
        raise ValueError(error_msg)
    
    if not subject_email:
        error_msg = "subject_email is required"
        logger.error(error_msg)
        raise ValueError(error_msg)
    
    if not os.path.exists(private_key_path):
        error_msg = f"Private key not found at: {private_key_path}"
        logger.error(error_msg)
        raise FileNotFoundError(error_msg)
    
    # ============================================================================
    # Step 2: Load the RSA private key from disk
    # ============================================================================
    try:
        with open(private_key_path, 'r') as f:
            private_key = f.read()
        logger.info("Private key loaded successfully")
    except IOError as e:
        logger.error(f"Failed to read private key: {e}")
        raise
    
    # ============================================================================
    # Step 3: Create and sign the JWT with the private key
    # ============================================================================
    # The JWT payload contains:
    # - iss (issuer): The consumer key of your Connected App
    # - sub (subject): The email/username of the user
    # - aud (audience): The Salesforce instance being accessed
    # - exp (expiration): When this token expires (prevents replay attacks)
    payload = {
        "iss": consumer_key,
        "sub": subject_email,
        "aud": salesforce_url,
        "exp": int(time.time()) + token_expiry
    }
    
    try:
        # Sign the JWT using RS256 (RSA Signature with SHA-256)
        encoded_jwt = jwt.encode(payload, private_key, algorithm='RS256')
        
        # PyJWT 2.0+ returns string, older versions return bytes - handle both
        if isinstance(encoded_jwt, bytes):
            encoded_jwt = encoded_jwt.decode('utf-8')
        
        logger.info("JWT created and signed successfully")
    except Exception as e:
        logger.error(f"Failed to encode JWT: {e}")
        raise
    
    # ============================================================================
    # Step 4: Send the JWT to Salesforce's OAuth endpoint to get access token
    # ============================================================================
    token_url = f"{salesforce_url}/services/oauth2/token"
    
    try:
        # Prepare the OAuth grant request
        payload_data = {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": encoded_jwt  # The signed JWT from above
        }
        
        logger.debug(f"Sending token request to: {token_url}")
        
        # Make HTTP POST request to exchange JWT for access token
        response = requests.post(
            token_url,
            data=payload_data,
            timeout=10
        )
        
        logger.debug(f"Token request returned status: {response.status_code}")
        
        # Raise an exception if HTTP status indicates an error
        response.raise_for_status()
        
    except requests.RequestException as e:
        logger.error(f"Token request failed: {e}")
        
        # Try to log detailed error response from Salesforce
        try:
            response_body = response.text
            logger.error(f"Response body: {response_body}")
        except:
            pass
        
        raise
    
    # ============================================================================
    # Step 5: Extract and return the access token from the response
    # ============================================================================
    try:
        response_data = response.json()
        
        # Check if Salesforce returned an error in the response
        if 'error' in response_data:
            error_msg = response_data.get('error_description', response_data.get('error'))
            logger.error(f"Salesforce error: {error_msg}")
            logger.debug(f"Full error response: {response_data}")
            raise ValueError(f"Salesforce API error: {error_msg}")
        
        # Extract the access token from successful response
        access_token = response_data['access_token']
        logger.info("Access token obtained successfully")
        
        return access_token
        
    except KeyError as e:
        logger.error(f"Missing 'access_token' in response: {response_data}")
        raise ValueError(f"Invalid response: missing access_token") from e
    except requests.JSONDecodeError as e:
        logger.error(f"Failed to parse JSON response: {e}")
        raise
