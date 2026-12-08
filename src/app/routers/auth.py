import os
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from app.models.user import User
from app.schemas.user import UserCreate, UserLogin, UserResponse
from app.services import user as user_service

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


def set_auth_cookies(
    response: Response,
    user_id: str,
) -> None:
    secure = os.getenv(
        "COOKIE_SECURE",
        "false",
    ).lower() == "true"

    response.set_cookie(
        key=ACCESS_COOKIE,
        value=create_access_token(user_id),
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=60 * 60,
        path="/api",
    )

    response.set_cookie(
        key=REFRESH_COOKIE,
        value=create_refresh_token(user_id),
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=7 * 24 * 60 * 60,
        path="/api/auth",
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    user_data: UserCreate,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    try:
        user = user_service.create_user(
            db=db,
            email=user_data.email,
            display_name=user_data.display_name,
            password=user_data.password,
        )

        set_auth_cookies(
            response,
            str(user.id),
        )

        return UserResponse.model_validate(user)

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.post(
    "/login",
    response_model=UserResponse,
)
def login_user(
    user_data: UserLogin,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    user = user_service.get_user_by_email(
        db=db,
        email=user_data.email,
    )

    if user is None or not user_service.verify_password(
        user_data.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    set_auth_cookies(
        response,
        str(user.id),
    )

    return UserResponse.model_validate(user)


@router.post(
    "/refresh",
    response_model=UserResponse,
)
def refresh_session(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    refresh_token = request.cookies.get(REFRESH_COOKIE)

    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )

    user_id_text = decode_refresh_token(refresh_token)

    try:
        user_id = UUID(user_id_text)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        ) from error

    user = user_service.get_user_by_id(
        db=db,
        user_id=user_id,
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User no longer exists",
        )

    set_auth_cookies(
        response,
        str(user.id),
    )

    return UserResponse.model_validate(user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
)
def logout(response: Response) -> None:
    response.delete_cookie(
        key=ACCESS_COOKIE,
        path="/api",
    )

    response.delete_cookie(
        key=REFRESH_COOKIE,
        path="/api/auth",
    )


@router.get(
    "/me",
    response_model=UserResponse,
)
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    return current_user