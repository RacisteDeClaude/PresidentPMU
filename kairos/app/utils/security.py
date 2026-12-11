import re
import unicodedata
from functools import wraps
import bleach
from flask import abort, request
from flask_login import current_user
from app.extensions import db
from app.models.admin import AdminLog


ALLOWED_TAGS = ["b", "i", "em", "strong", "p", "br", "ul", "ol", "li", "code"]


def sanitize_text(value: str | None, allow_basic_html: bool = False) -> str:
    if not value:
        return ""
    cleaned = value.strip()
    if allow_basic_html:
        return bleach.clean(cleaned, tags=ALLOWED_TAGS, attributes={}, strip=True)
    return bleach.clean(cleaned, tags=[], attributes={}, strip=True)


def slugify(value: str, max_length: int = 180) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value.lower()).strip()
    value = re.sub(r"[-\s]+", "-", value)
    return value[:max_length].strip("-")


def get_client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return (request.remote_addr or "0.0.0.0")[:45]


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)

    return decorated_function


def staff_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_staff:
            abort(403)
        return f(*args, **kwargs)

    return decorated_function


def log_admin_action(
    admin_id: int | None,
    action: str,
    target_type: str | None = None,
    target_id: int | None = None,
    metadata: dict | None = None,
) -> None:
    entry = AdminLog(
        admin_id=admin_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_json=metadata or {},
        ip_address=get_client_ip() if request else "system",
    )
    db.session.add(entry)
