"""Scopes por rol. El login de interfaz-api emite el token con estos scopes; cms-api y metricas-api los validan."""
ADMIN_SCOPES = [
    "articles:write", "articles:publish", "landing:write", "templates:write",
    "vlogs:write", "metrics:read", "comments:write", "comments:read",
    "me:articles:write", "me:articles:publish",
    "content:read",  # Panel > Publicados consulta /build/articles
]
USER_SCOPES = ["comments:write", "comments:read", "me:articles:write", "me:articles:publish"]
GENERATOR_SCOPES = ["content:read"]
