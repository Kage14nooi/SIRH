"""Graphe de dépendances entre apps (architecture.md §3.1) : du bas niveau vers le haut niveau, sans cycle.

Remplace `import-linter` par un contrôle équivalent sans dépendance supplémentaire : analyse AST de chaque module
applicatif (hors tests et migrations), y compris les imports faits dans les fonctions.
Ajouter une app = ajouter sa ligne ici ; ajouter une dépendance = la justifier ici, en revue.
"""
import ast
from pathlib import Path

APPS = Path(__file__).resolve().parents[2]

# app -> apps (ou sous-paquets) qu'elle a le droit d'importer. « payroll.engine » = noyau PUR (sans Django ni base).
ALLOWED = {
    "core": set(),
    "tenants": {"core"},
    "accounts": {"core", "tenants"},
    "audit": {"core"},
    "payroll.engine": set(),  # noyau pur : un nœud À PART (il n'importe rien d'applicatif, donc aucun cycle réel)
    "localization": {"core", "payroll.engine"},
    "payroll": {"core", "tenants", "accounts", "localization", "payroll.engine"},
    # Pointage : noyaux purs (moteur de présence, connecteurs) = nœuds à part ; l'app ne dépend que de core et tenants.
    "attendance.engine": set(),
    "attendance.connectors": set(),
    "attendance": {"core", "tenants", "attendance.engine", "attendance.connectors"},
    "organization": {"core", "tenants"},
    "employees": {"core", "tenants", "accounts", "organization"},
    "contracts": {"core", "tenants", "accounts", "organization", "employees"},
    "workflows": {"core", "tenants", "accounts", "employees"},
    "leaves": {"core", "tenants", "accounts", "employees", "workflows"},
    "notifications": {"core", "tenants", "accounts"},
}


def _targets(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        for name in names:
            parts = name.split(".")
            if parts[0] == "apps" and len(parts) > 1:
                kernels = {("payroll", "engine"), ("attendance", "engine"), ("attendance", "connectors")}
                yield ".".join(parts[1:3]) if len(parts) > 2 and (parts[1], parts[2]) in kernels else parts[1]


def _modules(app: str):
    folder = APPS / app.replace(".", "/")
    files = [p for p in folder.rglob("*.py") if "tests" not in p.parts and "migrations" not in p.parts]
    # Les noyaux purs (payroll.engine, attendance.engine, attendance.connectors) sont leurs propres nœuds.
    kernels = {"payroll": ("engine",), "attendance": ("engine", "connectors")}.get(app, ())
    files = [p for p in files if not (set(kernels) & set(p.relative_to(folder).parts))]
    return files


def test_every_app_is_declared_in_the_dependency_map():
    on_disk = {p.name for p in APPS.iterdir() if (p / "apps.py").exists()}
    declared = {a for a in ALLOWED if "." not in a}
    assert on_disk == declared, f"apps non déclarées dans ALLOWED : {on_disk ^ declared}"


def test_no_app_imports_a_higher_level_app():
    violations = []
    for app, allowed in ALLOWED.items():
        for module in _modules(app):
            for target in set(_targets(module)):
                if target == app:
                    continue
                if target not in allowed:
                    violations.append(f"{module.relative_to(APPS)} : {app} -> {target}")
    assert violations == [], "Dépendances interdites :\n" + "\n".join(violations)


def test_pure_kernels_have_no_django_or_database():
    """Les noyaux (moteur de paie, moteur de présence, connecteurs) ne dépendent de rien d'applicatif : c'est ce qui
    les rend déterministes, testables seuls et indépendants des fabricants."""
    offenders = []
    kernels = [APPS / "payroll" / "engine", APPS / "attendance" / "engine", APPS / "attendance" / "connectors"]
    for module in (m for kernel in kernels for m in kernel.rglob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else [])
            offenders += [f"{module.name}: {n}" for n in names if n.split(".")[0] in ("django", "apps", "rest_framework")]
    assert offenders == []


def test_there_is_no_import_cycle_between_apps():
    graph = {app: {t for m in _modules(app) for t in _targets(m)} - {app} for app in ALLOWED}

    def reaches(start, goal, seen=()):
        return any(n == goal or (n not in seen and reaches(n, goal, (*seen, n))) for n in graph.get(start, ()))

    cycles = [app for app in graph if reaches(app, app)]
    assert cycles == [], f"cycle d'imports impliquant : {cycles}"
