from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status

from .db import get_conn
from .models import (
    AuthResponse,
    LoginRequest,
    MeResponse,
    SignupRequest,
    UpdateUserRequest,
    UserOut,
)
from .security import create_access_token, decode_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
USER_COLUMNS = "id, name, email, picture"


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _to_user(row: dict[str, Any]) -> UserOut:
    return UserOut(
        id=row["id"],
        name=row["name"],
        email=row["email"],
        picture=row.get("picture"),
    )


def _validate_email(email: str) -> str:
    normalized = _normalize_email(email)
    if not EMAIL_RE.match(normalized):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid email address.",
        )
    return normalized


def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )

    token = authorization.split(" ", 1)[1].strip()
    user_id = decode_access_token(token)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )

    with get_conn() as conn:
        row = conn.execute(
            f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user_id,)
        ).fetchone()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User no longer exists.",
        )
    return row


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest) -> AuthResponse:
    email = _validate_email(payload.email)
    name = payload.name.strip()

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT 1 FROM users WHERE email = %s", (email,)
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email is already registered.",
            )

        user_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO users (id, name, email, password_hash)
            VALUES (%s, %s, %s, %s)
            """,
            (user_id, name, email, hash_password(payload.password)),
        )
        row = conn.execute(
            f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user_id,)
        ).fetchone()

    return AuthResponse(user=_to_user(row), token=create_access_token(user_id))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest) -> AuthResponse:
    email = _normalize_email(payload.email)

    with get_conn() as conn:
        row = conn.execute(
            f"SELECT {USER_COLUMNS}, password_hash FROM users WHERE email = %s",
            (email,),
        ).fetchone()

    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    return AuthResponse(user=_to_user(row), token=create_access_token(row["id"]))


@router.get("/me", response_model=MeResponse)
def me(user: dict[str, Any] = Depends(get_current_user)) -> MeResponse:
    return MeResponse(user=_to_user(user))


@router.patch("/me", response_model=MeResponse)
def update_me(
    payload: UpdateUserRequest,
    user: dict[str, Any] = Depends(get_current_user),
) -> MeResponse:
    assignments: list[str] = []
    values: list[Any] = []

    if payload.name is not None:
        assignments.append("name = %s")
        values.append(payload.name.strip())

    if payload.picture is not None:
        assignments.append("picture = %s")
        values.append(payload.picture)

    if payload.email is not None:
        email = _validate_email(payload.email)
        with get_conn() as conn:
            duplicate = conn.execute(
                "SELECT 1 FROM users WHERE email = %s AND id <> %s",
                (email, user["id"]),
            ).fetchone()
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email is already registered.",
            )
        assignments.append("email = %s")
        values.append(email)

    with get_conn() as conn:
        if assignments:
            values.append(user["id"])
            conn.execute(
                f"UPDATE users SET {', '.join(assignments)}, updated_at = now() WHERE id = %s",
                values,
            )
        row = conn.execute(
            f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user["id"],)
        ).fetchone()

    return MeResponse(user=_to_user(row))
