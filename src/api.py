"""
FastAPI REST API for License Management System.
Provides HTTP endpoints for license verification and management.
"""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from terminal_logger import logger
import uvicorn
import sys
import secrets

from config import Config
from database import db
from utils import (
    parse_duration,
    get_license_status,
    validate_license_key_format
)

# Configure logging
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
    level=Config.LOG_LEVEL
)
logger.add(
    Config.LOGS_DIR / f"api_{Config.LOG_FILE}",
    rotation="10 MB",
    retention="30 days",
    level=Config.LOG_LEVEL
)

# Initialize rate limiter
limiter = Limiter(key_func=get_remote_address)

# Initialize FastAPI app
app = FastAPI(
    title="License Management API",
    description="Professional licensing system API for verification and management",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add rate limiter to app
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Add trusted host middleware (optional, enabled when API_ALLOWED_HOSTS is set)
if Config.API_ALLOWED_HOSTS:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=Config.API_ALLOWED_HOSTS
    )

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=Config.API_ALLOWED_ORIGINS or [],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=[Config.API_KEY_HEADER_NAME, "Content-Type"],
)

# ==================== PYDANTIC MODELS ====================

class LicenseCreateRequest(BaseModel):
    """Request model for creating licenses"""
    group: str = Field(..., description="License group name")
    amount: int = Field(..., gt=0, le=100, description="Number of licenses to create (1-100)")
    duration: str = Field(..., description="Duration (e.g., 7d, 30d, 1m, 6m, 1y)")

class LicenseCheckResponse(BaseModel):
    """Response model for license check"""
    status: str = Field(..., description="License status: valid or invalid")
    group: Optional[str] = Field(None, description="License group name")
    is_expired: bool = Field(..., description="Whether the license is expired")
    expires_in: str = Field(..., description="Time remaining until expiration")
    created_at: str = Field(..., description="License creation timestamp")
    expires_at: str = Field(..., description="License expiration timestamp")
    assigned_to: Optional[str] = Field(None, description="User/tool assigned to license")

class LicenseExtendRequest(BaseModel):
    """Request model for extending license"""
    key: str = Field(..., description="License key")
    duration: str = Field(..., description="Additional duration (e.g., 7d, 30d, 1m)")

class LicenseAssignRequest(BaseModel):
    """Request model for assigning license"""
    key: str = Field(..., description="License key")
    user: str = Field(..., description="Username or tool identifier")

class LicenseListItem(BaseModel):
    """Model for individual license in list"""
    key: str
    status: str
    is_expired: bool
    time_remaining: str
    created_at: str
    expires_at: str
    assigned_to: Optional[str]

class APIResponse(BaseModel):
    """Generic API response model"""
    success: bool
    message: Optional[str] = None
    data: Optional[dict] = None

# ==================== MIDDLEWARE ====================

@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all incoming requests"""
    logger.info(f"{request.method} {request.url.path} - {get_remote_address(request)}")
    response = await call_next(request)
    logger.info(f"{request.method} {request.url.path} - Status: {response.status_code}")
    return response

@app.middleware("http")
async def enforce_api_key(request: Request, call_next):
    """Require API key for all API endpoints."""
    public_paths = {"/docs", "/redoc", "/openapi.json"}

    if request.method != "OPTIONS" and request.url.path not in public_paths:
        provided_key = request.headers.get(Config.API_KEY_HEADER_NAME)
        if not provided_key or not secrets.compare_digest(provided_key, Config.API_SECRET_KEY):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "success": False,
                    "error": "Unauthorized",
                    "detail": f"Missing or invalid API key. Provide it via '{Config.API_KEY_HEADER_NAME}' header."
                }
            )

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response

# ==================== API ENDPOINTS ====================

@app.get("/", tags=["Root"])
async def root():
    """Root endpoint - API information"""
    return {
        "name": "License Management API",
        "version": "1.0.0",
        "status": "operational",
        "endpoints": {
            "create_license": "/create/license/",
            "check_license": "/check/license/",
            "extend_license": "/extend/license/",
            "delete_license": "/delete/license/",
            "list_licenses": "/list/licenses/",
            "statistics": "/statistics/",
            "documentation": "/docs"
        }
    }

@app.get("/health", tags=["Health"])
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "database": "connected"
    }

@app.post("/create/license/", response_model=APIResponse, tags=["License Management"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def create_license(request: Request, license_req: LicenseCreateRequest):
    """
    Create licenses for a group.
    
    - **group**: Name of the license group
    - **amount**: Number of licenses to create (1-100)
    - **duration**: Duration string (e.g., 7d, 30d, 1m, 6m, 1y)
    
    Returns: JSON with created license keys
    """
    try:
        # Parse duration
        duration_days = parse_duration(license_req.duration)
        if duration_days is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid duration format. Use: 7d, 30d, 1m, 6m, 1y"
            )
        
        # Create licenses
        result = await db.create_licenses(
            license_req.group,
            license_req.amount,
            duration_days
        )
        
        if not result['success']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=result['error']
            )
        
        logger.info(
            f"Created {result['count']} licenses for group '{result['group']}' "
            f"via API from {get_remote_address(request)}"
        )
        
        return {
            "success": True,
            "message": f"Successfully created {result['count']} licenses",
            "data": {
                "keys": result['keys'],
                "count": result['count'],
                "group": result['group'],
                "duration_days": duration_days,
                "expires_at": result['expires_at']
            }
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating licenses via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

@app.get("/check/license/", response_model=LicenseCheckResponse, tags=["License Verification"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def check_license(request: Request, key: str):
    """
    Check license validity and get detailed information.
    
    - **key**: License key to check
    
    Returns: JSON with license status and details
    """
    try:
        # Validate format
        if not validate_license_key_format(key):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid license key format"
            )
        
        # Get license from database
        license_data = await db.get_license(key)
        
        if not license_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="License not found"
            )
        
        # Get detailed status
        status_info = get_license_status(license_data)
        
        logger.info(f"License check for '{key}' via API from {get_remote_address(request)}")
        
        return LicenseCheckResponse(
            status=status_info['status'],
            group=status_info['group'],
            is_expired=status_info['is_expired'],
            expires_in=status_info['time_remaining'],
            created_at=status_info['created_at'],
            expires_at=status_info['expires_at'],
            assigned_to=status_info['assigned_to']
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error checking license via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

@app.post("/extend/license/", response_model=APIResponse, tags=["License Management"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def extend_license(request: Request, extend_req: LicenseExtendRequest):
    """
    Extend license expiration by additional duration.
    
    - **key**: License key to extend
    - **duration**: Additional duration (e.g., 7d, 30d, 1m)
    
    Returns: JSON with new expiration date
    """
    try:
        # Parse duration
        duration_days = parse_duration(extend_req.duration)
        if duration_days is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid duration format. Use: 7d, 30d, 1m, 6m, 1y"
            )
        
        # Extend license
        result = await db.extend_license(extend_req.key, duration_days)
        
        if not result['success']:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=result['error']
            )
        
        logger.info(
            f"Extended license '{extend_req.key}' by {duration_days} days "
            f"via API from {get_remote_address(request)}"
        )
        
        return {
            "success": True,
            "message": result['message'],
            "data": {
                "key": extend_req.key,
                "extended_by_days": duration_days,
                "new_expiration": result['new_expiration']
            }
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error extending license via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

@app.delete("/delete/license/", response_model=APIResponse, tags=["License Management"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def delete_license(request: Request, key: str):
    """
    Delete a license by key.
    
    - **key**: License key to delete
    
    Returns: JSON with deletion confirmation
    """
    try:
        result = await db.delete_license(key)
        
        if not result['success']:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=result['error']
            )
        
        logger.info(f"Deleted license '{key}' via API from {get_remote_address(request)}")
        
        return {
            "success": True,
            "message": result['message'],
            "data": {"key": key}
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting license via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

@app.get("/list/licenses/", response_model=List[LicenseListItem], tags=["License Management"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def list_licenses(request: Request, group: str):
    """
    List all licenses in a group with their status.
    
    - **group**: License group name
    
    Returns: JSON array with all licenses in the group
    """
    try:
        licenses = await db.get_licenses_by_group(group)
        
        if not licenses:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No licenses found for group '{group.upper()}'"
            )
        
        # Format licenses
        license_list = []
        for lic in licenses:
            status_info = get_license_status(lic)
            license_list.append(
                LicenseListItem(
                    key=status_info['key'],
                    status=status_info['status'],
                    is_expired=status_info['is_expired'],
                    time_remaining=status_info['time_remaining'],
                    created_at=status_info['created_at'],
                    expires_at=status_info['expires_at'],
                    assigned_to=status_info['assigned_to']
                )
            )
        
        logger.info(
            f"Listed {len(license_list)} licenses for group '{group}' "
            f"via API from {get_remote_address(request)}"
        )
        
        return license_list
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing licenses via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

@app.post("/assign/license/", response_model=APIResponse, tags=["License Management"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def assign_license(request: Request, assign_req: LicenseAssignRequest):
    """
    Assign a license to a user or tool.
    
    - **key**: License key to assign
    - **user**: Username or tool identifier
    
    Returns: JSON with assignment confirmation
    """
    try:
        result = await db.assign_license(assign_req.key, assign_req.user)
        
        if not result['success']:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=result['error']
            )
        
        logger.info(
            f"Assigned license '{assign_req.key}' to '{assign_req.user}' "
            f"via API from {get_remote_address(request)}"
        )
        
        return {
            "success": True,
            "message": result['message'],
            "data": {
                "key": assign_req.key,
                "assigned_to": assign_req.user
            }
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error assigning license via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

@app.get("/statistics/", tags=["System"])
@limiter.limit(f"{Config.RATE_LIMIT_PER_MINUTE}/minute")
async def get_statistics(request: Request):
    """
    Get system-wide statistics.
    
    Returns: JSON with licensing system statistics
    """
    try:
        stats = await db.get_statistics()
        
        return {
            "success": True,
            "data": stats
        }
    
    except Exception as e:
        logger.error(f"Error getting statistics via API: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error: {str(e)}"
        )

# ==================== ERROR HANDLERS ====================

@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    """Handle 404 errors"""
    return JSONResponse(
        status_code=404,
        content={
            "success": False,
            "error": "Endpoint not found",
            "path": str(request.url.path)
        }
    )

@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    """Handle 500 errors"""
    logger.error(f"Internal server error: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": "Internal server error"
        }
    )

# ==================== STARTUP/SHUTDOWN ====================

@app.on_event("startup")
async def startup_event():
    """Run on API startup"""
    logger.success(f"API ready on http://{Config.API_HOST}:{Config.API_PORT}")

@app.on_event("shutdown")
async def shutdown_event():
    """Run on API shutdown"""
    logger.info("Shutting down License Management API...")

# ==================== MAIN ====================

def main():
    """Main function to run the API server"""
    try:
        logger.info("Starting API server")
        uvicorn.run(
            "api:app",
            host=Config.API_HOST,
            port=Config.API_PORT,
            reload=False,
            log_level="warning",
            access_log=False
        )
    except KeyboardInterrupt:
        logger.info("API server stopped by user")
    except Exception as e:
        logger.critical(f"Fatal error: {e}")
        raise

if __name__ == "__main__":
    main()
