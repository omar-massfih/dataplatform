from __future__ import annotations

import sys
from pathlib import Path

import check_no_comments
import yaml

MESSAGE = "transformation project config is forbidden"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def project_layer(models: object, layer: str) -> dict[str, object] | None:
    if not isinstance(models, dict):
        return None
    project = models.get("transformation")
    if not isinstance(project, dict):
        return None
    config = project.get(layer)
    if not isinstance(config, dict):
        return None
    return config


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    transformation = root / "transformation"
    if not transformation.is_dir():
        return []
    path = transformation / "dbt_project.yml"
    relative = "transformation/dbt_project.yml"
    if not path.is_file():
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    try:
        text = path.read_text(encoding="utf-8")
        loaded = yaml.safe_load(text)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as err:
        return [check_no_comments.Finding(relative, 1, f"could not read project: {err}")]
    if not isinstance(loaded, dict):
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    models = loaded.get("models")
    staging = project_layer(models, "staging")
    marts = project_layer(models, "marts")
    if staging is None or marts is None:
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    if staging.get("+materialized") != "view" or staging.get("+schema") != "staging":
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    if marts.get("+materialized") != "table" or marts.get("+schema") != "marts":
        return [check_no_comments.Finding(relative, 1, MESSAGE)]
    return []


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        args = sys.argv[1:]
    else:
        args = argv
    if args:
        root = Path(args[0]).resolve()
    else:
        root = repo_root()
    findings = check_tree(root)
    for item in findings:
        line = item.render()
        print(line)
    if findings:
        return 1
    return 0


if __name__ == "__main__":
    status = main()
    raise SystemExit(status)
