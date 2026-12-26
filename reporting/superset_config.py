import os

from flask_appbuilder.security.manager import AUTH_OAUTH
from sqlalchemy.engine import URL
from superset.security import SupersetSecurityManager

ISSUER = os.environ["SUPERSET_OIDC_ISSUER"].rstrip("/")
ADMIN_GROUP = "/superset-admins"
SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
SQLALCHEMY_DATABASE_URI = URL.create(
    "postgresql+psycopg2",
    host=os.environ["SUPERSET_POSTGRES_HOST"],
    port=5432,
    database="superset",
    username=os.environ["SUPERSET_METADATA_USER"],
    password=os.environ["SUPERSET_METADATA_PASSWORD"],
).render_as_string(hide_password=False)
WAREHOUSE_URI = URL.create(
    "postgresql+psycopg2",
    host=os.environ["SUPERSET_POSTGRES_HOST"],
    port=5432,
    database="ingest",
    username=os.environ["SUPERSET_WAREHOUSE_USER"],
    password=os.environ["SUPERSET_WAREHOUSE_PASSWORD"],
    query={"options": "-c default_transaction_read_only=on -c statement_timeout=15000"},
).render_as_string(hide_password=False)

ENABLE_PROXY_FIX = True
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
PUBLIC_ROLE_LIKE = "Public"
AUTH_TYPE = AUTH_OAUTH
AUTH_USER_REGISTRATION = True
AUTH_USER_REGISTRATION_ROLE = "Public"
AUTH_ROLES_SYNC_AT_LOGIN = True
AUTH_ROLES_MAPPING = {ADMIN_GROUP: ["Admin"]}
FEATURE_FLAGS = {
    "DASHBOARD_RBAC": True,
    "GLOBAL_ASYNC_QUERIES": False,
}
OAUTH_PROVIDERS = [
    {
        "name": "keycloak",
        "icon": "fa-key",
        "token_key": "access_token",
        "remote_app": {
            "client_id": "superset",
            "client_secret": os.environ["SUPERSET_OIDC_SECRET"],
            "server_metadata_url": f"{ISSUER}/.well-known/openid-configuration",
            "client_kwargs": {"scope": "openid email profile", "code_challenge_method": "S256"},
        },
    }
]


class KeycloakSecurityManager(SupersetSecurityManager):
    def get_oauth_user_info(self, provider, response):
        if provider != "keycloak":
            return super().get_oauth_user_info(provider, response)
        remote = self.oauth_remotes[provider]
        result = remote.get(f"{ISSUER}/protocol/openid-connect/userinfo", timeout=10)
        result.raise_for_status()
        claims = result.json()
        groups = claims.get("groups")
        if not isinstance(groups, list) or ADMIN_GROUP not in groups:
            return {}
        return {
            "username": f"keycloak:{claims['sub']}",
            "email": claims["email"],
            "first_name": claims.get("given_name", ""),
            "last_name": claims.get("family_name", ""),
            "role_keys": [ADMIN_GROUP],
        }

    def auth_user_oauth(self, userinfo):
        if userinfo.get("role_keys") != [ADMIN_GROUP]:
            return None
        return super().auth_user_oauth(userinfo)


CUSTOM_SECURITY_MANAGER = KeycloakSecurityManager
