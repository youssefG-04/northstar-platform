SECRET_KEY = 'spike-only'
DEBUG = False
USE_TZ = True
ALLOWED_HOSTS = ['*']
INSTALLED_APPS = ['core']
ROOT_URLCONF = 'urls'
MIDDLEWARE = ['tenancy.TenantMiddleware']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
_base = {'ENGINE': 'django.db.backends.postgresql', 'NAME': 'spike', 'HOST': '127.0.0.1', 'PORT': '55432'}
DATABASES = {
    # Application role: not table owner, NOBYPASSRLS. Persistent connection = pooled-connection reuse.
    'default': {**_base, 'USER': 'app_user', 'PASSWORD': 'app', 'CONN_MAX_AGE': 600},
    # Migration/seed role: owns tables.
    'owner': {**_base, 'USER': 'app_owner', 'PASSWORD': 'owner'},
}
