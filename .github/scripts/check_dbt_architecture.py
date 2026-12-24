from __future__ import annotations

import re
import sys
from pathlib import Path

import check_no_comments
import yaml

PATH_MESSAGE = "transformation model path is forbidden"
STAGING_NAME_MESSAGE = "staging model name is forbidden"
MARTS_NAME_MESSAGE = "marts model name is forbidden"
STAGING_SOURCE_MESSAGE = "staging must read one transform source"
STAGING_REF_MESSAGE = "staging ref is forbidden"
STAGING_JOIN_MESSAGE = "staging join is forbidden"
STAGING_CURRENT_MESSAGE = "staging must keep current rows"
STAR_MESSAGE = "select star is forbidden"
MARTS_SOURCE_MESSAGE = "marts source is forbidden"
MARTS_REF_MESSAGE = "marts must read staging or marts"
FACT_DATE_MESSAGE = "fact must join dim_date"
SOURCE_NAME_MESSAGE = "transform source name is forbidden"
PROJECT_MESSAGE = "transformation project config is forbidden"
SCHEMA_MESSAGE = "literal schema macro is missing"
TIER_MESSAGE = "bronze silver gold name is forbidden"

SOURCE_CALL = re.compile(
    r"""source\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]+)['"]\s*\)""",
    re.IGNORECASE,
)
REF_CALL = re.compile(r"""ref\(\s*['"]([^'"]+)['"]\s*\)""", re.IGNORECASE)
JOIN = re.compile(r"\bjoin\b", re.IGNORECASE)
CURRENT_ROWS = re.compile(r"valid_to\s+is\s+null", re.IGNORECASE)
COUNT_STAR = re.compile(r"\bcount\s*\(\s*\*\s*\)", re.IGNORECASE)
STAR = re.compile(r"\*")
STAGING_NAME = re.compile(r"^stg_[a-z0-9]+__[a-z0-9_]+$")
DIM_NAME = re.compile(r"^dim_[a-z0-9_]+$")
FACT_NAME = re.compile(r"^fct_[a-z0-9_]+$")
TIER_NAME = re.compile(r"(^|_)(bronze|silver|gold)(_|$)", re.IGNORECASE)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def finding(path: str, line: int, message: str) -> check_no_comments.Finding:
    return check_no_comments.Finding(path, line, message)


def line_of(text: str, pattern: re.Pattern[str]) -> int:
    for line_no, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            return line_no
    return 1


def source_calls(text: str) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    for match in SOURCE_CALL.finditer(text):
        calls.append((match.group(1), match.group(2)))
    return calls


def ref_calls(text: str) -> list[str]:
    calls: list[str] = []
    for match in REF_CALL.finditer(text):
        calls.append(match.group(1))
    return calls


def has_tier_name(value: str) -> bool:
    return TIER_NAME.search(value) is not None


def without_count_star(text: str) -> str:
    return COUNT_STAR.sub("", text)


def star_line(text: str) -> int:
    for line_no, line in enumerate(text.splitlines(), start=1):
        if STAR.search(without_count_star(line)):
            return line_no
    return 1


def check_star(path: Path, root: Path, text: str) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    if STAR.search(without_count_star(text)) is None:
        return []
    return [finding(relative, star_line(text), STAR_MESSAGE)]


def check_staging_sql(path: Path, root: Path, text: str) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    findings: list[check_no_comments.Finding] = []
    stem = path.stem
    if has_tier_name(stem):
        findings.append(finding(relative, 1, TIER_MESSAGE))
    if STAGING_NAME.fullmatch(stem) is None:
        findings.append(finding(relative, 1, STAGING_NAME_MESSAGE))
    sources = source_calls(text)
    if len(sources) != 1 or not sources[0][0].endswith("_transform"):
        findings.append(finding(relative, line_of(text, SOURCE_CALL), STAGING_SOURCE_MESSAGE))
    if REF_CALL.search(text):
        findings.append(finding(relative, line_of(text, REF_CALL), STAGING_REF_MESSAGE))
    if JOIN.search(text):
        findings.append(finding(relative, line_of(text, JOIN), STAGING_JOIN_MESSAGE))
    if CURRENT_ROWS.search(text) is None:
        findings.append(finding(relative, 1, STAGING_CURRENT_MESSAGE))
    findings.extend(check_star(path, root, text))
    return findings


def is_marts_ref(name: str) -> bool:
    return (
        STAGING_NAME.fullmatch(name) is not None
        or DIM_NAME.fullmatch(name) is not None
        or FACT_NAME.fullmatch(name) is not None
    )


def check_marts_sql(path: Path, root: Path, text: str) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    findings: list[check_no_comments.Finding] = []
    stem = path.stem
    if has_tier_name(stem):
        findings.append(finding(relative, 1, TIER_MESSAGE))
    is_dim = DIM_NAME.fullmatch(stem) is not None
    is_fact = FACT_NAME.fullmatch(stem) is not None
    if not is_dim and not is_fact:
        findings.append(finding(relative, 1, MARTS_NAME_MESSAGE))
    if SOURCE_CALL.search(text):
        findings.append(finding(relative, line_of(text, SOURCE_CALL), MARTS_SOURCE_MESSAGE))
    refs = ref_calls(text)
    if not refs:
        findings.append(finding(relative, 1, MARTS_REF_MESSAGE))
    for name in refs:
        if not is_marts_ref(name):
            findings.append(finding(relative, line_of(text, REF_CALL), MARTS_REF_MESSAGE))
            break
    if is_fact and "dim_date" not in refs:
        findings.append(finding(relative, 1, FACT_DATE_MESSAGE))
    findings.extend(check_star(path, root, text))
    return findings


def check_sql(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    parts = Path(relative).parts
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as err:
        return [finding(relative, 1, f"could not read SQL: {err}")]
    if len(parts) == 4 and parts[0] == "transformation" and parts[1] == "models":
        if parts[2] == "staging":
            return check_staging_sql(path, root, text)
        if parts[2] == "marts":
            return check_marts_sql(path, root, text)
    if parts[0] == "transformation" and parts[1] == "macros":
        return []
    return [finding(relative, 1, PATH_MESSAGE)]


def check_sources(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as err:
        return [finding(relative, 1, f"could not read sources: {err}")]
    if not isinstance(loaded, dict):
        return [finding(relative, 1, SOURCE_NAME_MESSAGE)]
    sources = loaded.get("sources")
    if not isinstance(sources, list) or not sources:
        return [finding(relative, 1, SOURCE_NAME_MESSAGE)]
    findings: list[check_no_comments.Finding] = []
    for source in sources:
        if not isinstance(source, dict):
            findings.append(finding(relative, 1, SOURCE_NAME_MESSAGE))
            continue
        name = source.get("name")
        schema = source.get("schema")
        if not isinstance(name, str) or not name.endswith("_transform"):
            findings.append(finding(relative, 1, SOURCE_NAME_MESSAGE))
        if not isinstance(schema, str) or schema != name:
            findings.append(finding(relative, 1, SOURCE_NAME_MESSAGE))
        if isinstance(name, str) and has_tier_name(name):
            findings.append(finding(relative, 1, TIER_MESSAGE))
    return findings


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


def check_project(path: Path, root: Path) -> list[check_no_comments.Finding]:
    relative = check_no_comments.rel(path, root)
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as err:
        return [finding(relative, 1, f"could not read project: {err}")]
    if not isinstance(loaded, dict):
        return [finding(relative, 1, PROJECT_MESSAGE)]
    staging = project_layer(loaded.get("models"), "staging")
    marts = project_layer(loaded.get("models"), "marts")
    if staging is None or marts is None:
        return [finding(relative, 1, PROJECT_MESSAGE)]
    if staging.get("+materialized") != "view" or staging.get("+schema") != "staging":
        return [finding(relative, 1, PROJECT_MESSAGE)]
    if marts.get("+materialized") != "table" or marts.get("+schema") != "marts":
        return [finding(relative, 1, PROJECT_MESSAGE)]
    return []


def check_tree(root: Path) -> list[check_no_comments.Finding]:
    transformation = root / "transformation"
    if not transformation.is_dir():
        return []
    findings: list[check_no_comments.Finding] = []
    project = transformation / "dbt_project.yml"
    if project.is_file():
        findings.extend(check_project(project, root))
    else:
        findings.append(finding("transformation/dbt_project.yml", 1, PROJECT_MESSAGE))
    macro = transformation / "macros" / "generate_schema_name.sql"
    if not macro.is_file():
        findings.append(
            finding("transformation/macros/generate_schema_name.sql", 1, SCHEMA_MESSAGE)
        )
    sources = transformation / "models" / "staging" / "sources.yml"
    if sources.is_file():
        findings.extend(check_sources(sources, root))
    else:
        findings.append(
            finding("transformation/models/staging/sources.yml", 1, SOURCE_NAME_MESSAGE)
        )
    models = transformation / "models"
    if models.is_dir():
        for path in check_no_comments.iter_files(models):
            relative = check_no_comments.rel(path, root)
            parts = Path(relative).parts
            if path.suffix.lower() == ".sql":
                findings.extend(check_sql(path, root))
                continue
            if relative == "transformation/models/staging/sources.yml":
                continue
            if len(parts) >= 3 and parts[2] in {"staging", "marts"}:
                findings.append(finding(relative, 1, PATH_MESSAGE))
                continue
            findings.append(finding(relative, 1, PATH_MESSAGE))
    return findings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]).resolve() if args else repo_root()
    findings = check_tree(root)
    for item in findings:
        print(item.render())
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
