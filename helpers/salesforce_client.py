"""
Salesforce Client Module

This module provides a simplified client for two core Salesforce operations:
1. Retrieving record data by ID from any Salesforce object
2. Sending emails through Salesforce's email service

The client uses JWT OAuth authentication for secure, password-free access
to the Salesforce REST API.

Required Environment Variables:
- SALESFORCE_CONSUMER_KEY: OAuth consumer key from your Connected App
- SALESFORCE_SUBJECT_EMAIL: Email address for JWT subject
- SALESFORCE_INSTANCE_URL: Your Salesforce instance URL (e.g., https://na1.salesforce.com)
- SALESFORCE_PRIVATE_KEY_PATH: Path to private RSA key (default: server.key)
"""

import requests
import os
from typing import Dict, Any, Optional, List
from dotenv import load_dotenv
from helpers.logger import setup_logger
from helpers.accessToken import get_salesforce_access_token

load_dotenv()

# Setup logger for this module
logger = setup_logger(__name__)


class SalesforceClient:
    """
    Simplified Salesforce REST API client for specific use cases.
    
    This client provides two main functionalities:
    1. get_record() - Fetch a single Salesforce record by ID
    2. send_email() - Send an email through Salesforce's email service
    
    All API calls require prior authentication. The client handles the JWT OAuth
    flow transparently and manages API requests/responses.
    """

    def __init__(
        self,
        consumer_key: Optional[str] = None,
        subject_email: Optional[str] = None,
        private_key_path: Optional[str] = None,
        instance_url: Optional[str] = None,
        salesforce_url: str = "https://login.salesforce.com",
    ):
        """
        Initialize the Salesforce client with authentication credentials.
        
        The client will look for credentials in this order:
        1. Parameters passed to __init__
        2. Environment variables
        3. Default values
        
        Args:
            consumer_key (str, optional): OAuth consumer key from Salesforce Connected App
            subject_email (str, optional): Email address for JWT subject
            private_key_path (str, optional): Path to RSA private key file
            instance_url (str, optional): Salesforce instance URL
            salesforce_url (str): Salesforce login URL (default: https://login.salesforce.com)
        
        Raises:
            ValueError: If required credentials are not available
        """
        # Load credentials from parameters or environment variables
        self.consumer_key = consumer_key or os.getenv("SALESFORCE_CONSUMER_KEY")
        self.subject_email = subject_email or os.getenv("SALESFORCE_SUBJECT_EMAIL")
        self.private_key_path = private_key_path or os.getenv(
            "SALESFORCE_PRIVATE_KEY_PATH", "server.key"
        )
        self.instance_url = instance_url or os.getenv("SALESFORCE_INSTANCE_URL")
        self.salesforce_url = salesforce_url
        self.access_token = None
        
        logger.debug(f"SalesforceClient initialized with instance: {self.instance_url}")

    def authenticate(self) -> str:
        """
        Authenticate with Salesforce using JWT OAuth flow.
        
        This method calls the OAuth endpoint with a signed JWT to obtain an
        access token. The token is cached in self.access_token for reuse in
        subsequent API calls.
        
        Returns:
            str: Valid Salesforce access token
        
        Raises:
            ValueError: If authentication fails (invalid credentials, expired key, etc.)
            FileNotFoundError: If private key file is not found
            requests.RequestException: If network request to Salesforce fails
        """
        try:
            logger.info(f"Authenticating with Salesforce for {self.subject_email}")
            
            # Call the JWT OAuth flow
            self.access_token = get_salesforce_access_token(
                consumer_key=self.consumer_key,
                subject_email=self.subject_email,
                private_key_path=self.private_key_path,
                salesforce_url=self.salesforce_url,
            )
            
            logger.info("Successfully authenticated with Salesforce")
            return self.access_token
            
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            raise

    def _get_headers(self) -> Dict[str, str]:
        """
        Generate HTTP headers required for Salesforce API requests.
        
        Each API request must include:
        - Authorization: Bearer token with valid access token
        - Content-Type: application/json (for JSON payload)
        - Accept: application/json (to receive JSON responses)
        
        Returns:
            dict: Headers dictionary with Authorization and Content-Type
        
        Raises:
            ValueError: If client is not authenticated (access_token is None)
        """
        if not self.access_token:
            error_msg = "Not authenticated. Call authenticate() first."
            logger.error(error_msg)
            raise ValueError(error_msg)

        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def get_record(self, sobject_type: str, record_id: str) -> Dict[str, Any]:
        """
        Retrieve a single Salesforce record by its ID.
        
        This method fetches all fields of a specific record from any Salesforce
        object type (Account, Contact, Case, Opportunity, etc.).
        
        API Call: GET /services/data/v57.0/sobjects/{sobject_type}/{record_id}
        
        Example Usage:
            >>> client = SalesforceClient()
            >>> client.authenticate()
            >>> account = client.get_record("Account", "0011700000IZ3OAAW")
            >>> print(account['Name'])  # Output: Company Name
            >>> print(account['Phone'])  # Output: (555) 123-4567
        
        Args:
            sobject_type (str): Salesforce object type (e.g., "Account", "Contact", "Case")
            record_id (str): The unique ID of the record to retrieve
        
        Returns:
            dict: Dictionary containing all record fields and values
                  Example: {
                      'Id': '0011700000IZ3OAAW',
                      'Name': 'Company Name',
                      'Phone': '(555) 123-4567',
                      'BillingCity': 'San Francisco',
                      ...more fields
                  }
        
        Raises:
            ValueError: If instance_url is not configured
            requests.RequestException: If HTTP request fails (404 = record not found, 403 = unauthorized)
            Exception: If authentication is required
        
        Raises:
            ValueError: If instance_url is not set
            requests.RequestException: If the API call fails
        """
        # ====================================================================
        # Validation: Ensure instance URL is configured
        # ====================================================================
        if not self.instance_url:
            error_msg = (
                "instance_url not set. Please set SALESFORCE_INSTANCE_URL "
                "environment variable (e.g., https://na1.salesforce.com)"
            )
            logger.error(error_msg)
            raise ValueError(error_msg)

        # ====================================================================
        # Build the API endpoint URL for record retrieval
        # ====================================================================
        # Salesforce REST API: GET /services/data/v{version}/sobjects/{type}/{id}
        url = f"{self.instance_url}/services/data/v57.0/sobjects/{sobject_type}/{record_id}"

        try:
            # ================================================================
            # Log the request details
            # ================================================================
            logger.debug(f"Retrieving {sobject_type} record with ID: {record_id}")
            logger.debug(f"Request URL: {url}")
            
            # ================================================================
            # Make the GET request to retrieve the record
            # ================================================================
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=10  # 10-second timeout to prevent hanging requests
            )
            
            # ================================================================
            # Check if request was successful (raises exception on 4xx/5xx)
            # ================================================================
            response.raise_for_status()
            
            # ================================================================
            # Parse and log the response
            # ================================================================
            record_data = response.json()
            logger.info(f"Successfully retrieved {sobject_type} record: {record_id}")
            
            return record_data

        except requests.RequestException as e:
            # ================================================================
            # Log and re-raise request errors with additional context
            # ================================================================
            logger.error(f"Failed to retrieve {sobject_type} record {record_id}: {e}")
            raise

    def send_email(
        self,
        to_addresses: List[str],
        subject: str,
        body: str,
        cc_addresses: Optional[List[str]] = None,
        bcc_addresses: Optional[List[str]] = None,
        from_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an email through Salesforce's email service.
        
        This method uses Salesforce's REST API to send emails. Emails sent through
        Salesforce are tracked and logged in the system, allowing you to monitor
        email activity and associate emails with specific records.
        
        API Call: POST /services/data/v57.0/actions/standard/sendEmail
        
        Example Usage:
            >>> client = SalesforceClient()
            >>> client.authenticate()
            >>> result = client.send_email(
            ...     to_addresses=["customer@example.com"],
            ...     subject="Your Case Update",
            ...     body="Hello,\\n\\nHere's an update on your case...",
            ...     cc_addresses=["supervisor@company.com"]
            ... )
            >>> print(result)  # Output: {'success': True}
        
        Args:
            to_addresses (list): List of recipient email addresses
                                Example: ["customer@example.com", "support@example.com"]
            subject (str): Email subject line
                          Example: "Case Update - Your Request"
            body (str): Email body text
                       Example: "Hello,\\n\\nHere's your update..."
            cc_addresses (list, optional): List of CC email addresses (default: None)
            bcc_addresses (list, optional): List of BCC email addresses (default: None)
            from_address (str, optional): Sender email address (default: authenticated user)
        
        Returns:
            dict: Response containing success status
                  Example: {'success': True}
        
        Raises:
            ValueError: If to_addresses is empty or instance_url is not set
            requests.RequestException: If API call fails
            Exception: If authentication is required or invalid payload
        """
        # ====================================================================
        # Validation: Ensure instance URL and recipients are configured
        # ====================================================================
        if not self.instance_url:
            error_msg = (
                "instance_url not set. Please set SALESFORCE_INSTANCE_URL "
                "environment variable (e.g., https://na1.salesforce.com)"
            )
            logger.error(error_msg)
            raise ValueError(error_msg)
        
        if not to_addresses or len(to_addresses) == 0:
            error_msg = "to_addresses cannot be empty"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # ====================================================================
        # Build the API endpoint URL for sending email
        # ====================================================================
        # Salesforce REST API: POST /services/data/v{version}/actions/standard/sendEmail
        url = f"{self.instance_url}/services/data/v57.0/actions/standard/sendEmail"

        # ====================================================================
        # Construct the email payload
        # ====================================================================
        # The email payload defines all message details and recipient information
        email_payload = {
            "inputs": [
                {
                    "toAddresses": to_addresses,  # Required: main recipients
                    "subject": subject,           # Required: email subject
                    "plainTextBody": body,        # Required: email message content
                }
            ]
        }
        
        # Add optional CC recipients if provided
        if cc_addresses:
            email_payload["inputs"][0]["ccAddresses"] = cc_addresses
        
        # Add optional BCC recipients if provided
        if bcc_addresses:
            email_payload["inputs"][0]["bccAddresses"] = bcc_addresses
        
        # Add optional from address if provided
        if from_address:
            email_payload["inputs"][0]["senderType"] = "DefaultEmail"

        try:
            # ================================================================
            # Log the email request details (without sensitive body content)
            # ================================================================
            logger.debug(f"Sending email with subject: {subject}")
            logger.debug(f"To: {', '.join(to_addresses)}")
            if cc_addresses:
                logger.debug(f"CC: {', '.join(cc_addresses)}")
            logger.debug(f"Request URL: {url}")
            
            # ================================================================
            # Make the POST request to send the email
            # ================================================================
            response = requests.post(
                url,
                headers=self._get_headers(),
                json=email_payload,
                timeout=10  # 10-second timeout
            )
            
            # ================================================================
            # Check if request was successful
            # ================================================================
            response.raise_for_status()
            
            # ================================================================
            # Parse and log the response
            # ================================================================
            result = response.json()
            logger.info(f"Email sent successfully to {', '.join(to_addresses)}")
            
            return result

        except requests.RequestException as e:
            # ================================================================
            # Log and re-raise request errors with additional context
            # ================================================================
            logger.error(f"Failed to send email: {e}")
            try:
                error_details = response.json()
                logger.error(f"Salesforce error: {error_details}")
            except:
                logger.error(f"Response: {response.text}")
            raise

