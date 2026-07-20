"""
Authentication endpoints and current-user authorization dependencies.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
import re

from pydantic import BaseModel, field_validator

from app.core.database import get_db
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

# Standard OAuth2 scheme to extract bearer token from Authorization header
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


# --- PYDANTIC MODEL SCHEMAS ---

class UserRegister(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        # Standard offline regex check for email format validation
        if not re.match(r"^[^@]+@[^@]+\.[^@]+$", v):
            raise ValueError("Invalid email format")
        return v


class UserOut(BaseModel):
    id: int
    email: str
    tenant_id: str


class Token(BaseModel):
    access_token: str
    token_type: str

class ChangePassword(BaseModel):
    old_password: str
    new_password: str


# --- ENDPOINTS ---

@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(user_in: UserRegister):
    """Registers a new user account and creates a unique tenant workspace ID."""
    with get_db() as db:
        cursor = db.cursor()
        
        # Check if user already exists
        cursor.execute("SELECT id FROM users WHERE email = ?", (user_in.email,))
        if cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User with this email is already registered."
            )
            
        hashed = hash_password(user_in.password)
        tenant_id = uuid.uuid4().hex  # Generate unique tenant workspace ID
        
        cursor.execute(
            "INSERT INTO users (email, hashed_password, tenant_id) VALUES (?, ?, ?)",
            (user_in.email, hashed, tenant_id)
        )
        db.commit()
        user_id = cursor.lastrowid
        
        return UserOut(id=user_id, email=user_in.email, tenant_id=tenant_id)


@router.post("/token", response_model=Token)
async def login_for_access_token(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]):
    """Authenticates credentials and returns a JWT access token."""
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT * FROM users WHERE email = ?", (form_data.username,))
        user = cursor.fetchone()
        
        if not user or not verify_password(form_data.password, user["hashed_password"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
            
        access_token = create_access_token(data={"sub": user["email"], "uid": user["id"]})
        return Token(access_token=access_token, token_type="bearer")


# --- AUTH DEPENDENCY ---

async def get_current_user(token: Annotated[str, Depends(oauth2_scheme)]):
    """Dependency that extracts the token, verifies the signature, and loads the active user."""
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    user_id = payload.get("uid")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT id, email, tenant_id FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )
            
        # Return dict matching user details
        return dict(user)


@router.post("/password")
async def change_password(
    data: ChangePassword,
    current_user: dict = Depends(get_current_user)
):
    """Changes the authenticated user's password."""
    with get_db() as db:
        cursor = db.cursor()
        cursor.execute("SELECT hashed_password FROM users WHERE id = ?", (current_user["id"],))
        user = cursor.fetchone()
        
        if not verify_password(data.old_password, user["hashed_password"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect old password",
            )
            
        hashed = hash_password(data.new_password)
        cursor.execute("UPDATE users SET hashed_password = ? WHERE id = ?", (hashed, current_user["id"]))
        db.commit()
        return {"message": "Password changed successfully"}
