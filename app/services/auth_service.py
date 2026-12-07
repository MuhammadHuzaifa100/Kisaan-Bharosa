"""Password hashing, access tokens and the account dependencies.

Two rules are enforced here rather than in the routers: nothing may grant itself a staff
role, and the bootstrap account is the only way an inspector is created.
"""

import hashlib
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import User

MIN_STAFF_PASSWORD_LENGTH = 12

# auto_error=False so that the optional-user dependency can distinguish "no header" from
# "bad header" and let anonymous visitors through on the endpoints that allow it.
_bearer_scheme = HTTPBearer(auto_error=False)


def _bcrypt_payload(password: str) -> bytes:
    """bcrypt silently ignores everything past 72 bytes, so long passphrases are hashed
    down to a digest first instead of quietly sharing a prefix."""
    encoded = password.encode("utf-8")
    if len(encoded) > 72:
        return hashlib.sha256(encoded).hexdigest().encode("ascii")
    return encoded


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_bcrypt_payload(password), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(_bcrypt_payload(password), hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        # A malformed hash in the database must read as a failed login, not a 500.
        return False


def create_access_token(user: User) -> str:
    issued = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "iat": issued,
        "exp": issued + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def ensure_bootstrap_inspector(db: Session) -> User | None:
    """Create the operator-configured inspector account, once.

    An existing account with that address is never modified: the bootstrap is a
    convenience for a fresh database, not a way to escalate an account.
    """
    email = settings.BOOTSTRAP_INSPECTOR_EMAIL.strip().lower()
    if not email:
        return None

    password = settings.BOOTSTRAP_INSPECTOR_PASSWORD
    if len(password) < MIN_STAFF_PASSWORD_LENGTH:
        raise RuntimeError(
            f"BOOTSTRAP_INSPECTOR_PASSWORD must be at least {MIN_STAFF_PASSWORD_LENGTH} characters."
        )

    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        return existing

    inspector = User(
        email=email,
        hashed_password=hash_password(password),
        full_name=settings.BOOTSTRAP_INSPECTOR_NAME,
        role="inspector",
        organization="Quality Assurance",
    )
    db.add(inspector)
    db.commit()
    db.refresh(inspector)
    return inspector


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _user_from_credentials(
    credentials: HTTPAuthorizationCredentials | None, db: Session
) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
    except jwt.PyJWTError:
        # The decoder's reason is not the caller's business, and chaining it would put
        # the token's failure detail in the traceback.
        raise _unauthorized("Your session is no longer valid. Please sign in again.") from None

    subject = claims.get("sub")
    if not subject:
        raise _unauthorized("Your session is no longer valid. Please sign in again.")

    user = db.get(User, int(subject))
    if user is None:
        raise _unauthorized("Your session is no longer valid. Please sign in again.")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    user = _user_from_credentials(credentials, db)
    if user is None:
        raise _unauthorized("Sign in to continue.")
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """For endpoints that accept anonymous submissions but attach an owner when known."""
    return _user_from_credentials(credentials, db)


def require_staff(user: User = Depends(get_current_user)) -> User:
    if not user.is_staff:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is restricted to inspection staff.",
        )
    return user
