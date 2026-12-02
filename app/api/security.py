from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies import ApiContainer, get_api_container
from app.api.errors import api_error, invalid_session_error, unavailable_error
from app.api.models import AuthenticatedPrincipal
from app.auth.errors import AuthError

bearer_scheme = HTTPBearer(auto_error=False)


def require_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise invalid_session_error()
    return credentials.credentials


def require_principal(
    token: str = Depends(require_bearer_token),
    container: ApiContainer = Depends(get_api_container),
) -> AuthenticatedPrincipal:
    return resolve_principal(token, container)


def resolve_principal(token, container, *, expected_auth_user_id=None):
    if container.token_verifier is None or container.principal_repository is None:
        raise unavailable_error()
    try:
        user = container.token_verifier.get_user(access_token=token)
    except AuthError as exc:
        from app.api.errors import map_session_error

        raise map_session_error(exc) from exc
    if expected_auth_user_id is not None and user.user_id != expected_auth_user_id:
        raise invalid_session_error()
    # Once Supabase has verified the token, the trainer lookup and the session
    # guard need only its user: they run together (one round trip instead of
    # two on every authenticated request). Outcomes keep their sequential
    # order: a lookup failure or a missing trainer decides first, exactly as
    # when the guard ran only afterwards.
    account_service = container.account_service
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="principal") as pool:
        trainer_lookup = pool.submit(
            container.principal_repository.find_by_auth_user_id, user.user_id
        )
        # Session revocation cannot be bypassed by switching registration/profile UI off.
        session_guard = (
            pool.submit(account_service.valid_session, user.user_id, token)
            if account_service is not None
            else None
        )
    try:
        trainer = trainer_lookup.result()
    except AuthError as exc:
        raise unavailable_error() from exc
    if trainer is None:
        raise invalid_session_error()
    if session_guard is not None:
        try:
            if not session_guard.result():
                raise invalid_session_error()
        except AuthError:
            raise unavailable_error() from None
    return AuthenticatedPrincipal.from_trainer(trainer)


def require_enabled_principal(
    principal: AuthenticatedPrincipal = Depends(require_principal),
) -> AuthenticatedPrincipal:
    if not principal.globally_enabled:
        raise api_error(403, "TRAINER_DISABLED", "Trainer is disabled.")
    return principal


def require_admin_principal(
    principal: AuthenticatedPrincipal = Depends(require_enabled_principal),
) -> AuthenticatedPrincipal:
    if not principal.is_admin:
        raise api_error(403, "ADMIN_REQUIRED", "Administrator access is required.")
    return principal
