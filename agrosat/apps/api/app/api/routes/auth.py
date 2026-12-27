"""Account registration, login and current-user endpoints."""

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.db.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_response(service: AuthService, user: User) -> TokenResponse:
    """Issue an access token and build its response envelope."""
    access_token, expires_at = service.issue_token(user)
    return TokenResponse(
        access_token=access_token,
        expires_at=expires_at,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=TokenResponse)
def register(body: RegisterRequest, session: DbSession) -> TokenResponse:
    """Create an account and issue its first access token."""
    service = AuthService(session)
    user = service.register(
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        preferred_language=body.preferred_language,
    )
    return _token_response(service, user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, session: DbSession) -> TokenResponse:
    """Authenticate with an email address and password."""
    service = AuthService(session)
    user = service.authenticate(email=body.email, password=body.password)
    return _token_response(service, user)


@router.get("/me", response_model=UserResponse)
def current_user(user: CurrentUser) -> UserResponse:
    """Return the authenticated user."""
    return UserResponse.model_validate(user)
