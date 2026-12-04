import subprocess
import sys


def test_urlconf_imports_without_tenant_and_schema_is_clean():
    """Régression : le chargement des URLs et la génération du schéma doivent marcher sans tenant."""
    code = (
        "import django, os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings.test'; django.setup();"
        "from django.urls import get_resolver; get_resolver().url_patterns;"
        "from drf_spectacular.generators import SchemaGenerator;"
        "from apps.core.schema import TenantSafeSchemaGenerator as G; G().get_schema(request=None, public=True)"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
