import ast
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[3] / "backend"
TRANSPORT_AND_INFRA = {
    "flask",
    "flask_jwt_extended",
    "flask_sock",
    "werkzeug",
    "sqlalchemy",
    "mysql",
    "redis",
    "rq",
    "marshmallow",
    "alembic",
}
OUTER_LAYERS = {"api", "bootstrap", "infra", "worker"}


def test_layer_dependencies_point_inward():
    violations = []
    rules = {
        "domain": (OUTER_LAYERS | {"services"}, TRANSPORT_AND_INFRA),
        "services": (OUTER_LAYERS, TRANSPORT_AND_INFRA),
        "api": ({"bootstrap", "infra", "worker"}, set()),
    }
    for layer, (forbidden_layers, forbidden_packages) in rules.items():
        for source in (BACKEND / layer).rglob("*.py"):
            package_parts = ("backend", *source.relative_to(BACKEND).parts[:-1])
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    imports = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        prefix = ".".join(
                            package_parts[: len(package_parts) - node.level + 1]
                        )
                        module = ".".join(
                            part for part in (prefix, node.module) if part
                        )
                    else:
                        module = node.module or ""
                    imports = [f"{module}.{alias.name}" for alias in node.names]
                else:
                    continue
                for name in imports:
                    parts = name.split(".")
                    if parts[0] in forbidden_packages or (
                        parts[0] == "backend"
                        and len(parts) > 1
                        and parts[1] in forbidden_layers
                    ):
                        violations.append(
                            f"{source.relative_to(BACKEND)}:{node.lineno}: {name}"
                        )
    assert not violations, "\n".join(violations)
