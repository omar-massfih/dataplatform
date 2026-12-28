from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        str_min_length=1,
    )


class Defaults(StrictModel):
    template: str
    start_date: str
    timezone: str
    tags: list[str] = Field(min_length=1)


class IngestionDag(StrictModel):
    dag_id: str
    manifest: str
    schedule: str
    asset: str


class DbtDag(StrictModel):
    dag_id: str
    schedule: list[str] = Field(min_length=1)


class IngestionFile(StrictModel):
    defaults: Defaults
    dags: list[IngestionDag] = Field(min_length=1)


class DbtFile(StrictModel):
    defaults: Defaults
    dags: list[DbtDag] = Field(min_length=1)


def project_root() -> Path:
    return Path(__file__).resolve().parent


def environment(template_dir: Path) -> Environment:
    loader_path = str(template_dir)
    loader = FileSystemLoader(loader_path)
    return Environment(
        loader=loader,
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def load_yaml(path: Path) -> object:
    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text)


def load_ingestion(path: Path) -> IngestionFile:
    loaded = load_yaml(path)
    return IngestionFile.model_validate(loaded)


def load_dbt(path: Path) -> DbtFile:
    loaded = load_yaml(path)
    return DbtFile.model_validate(loaded)


def merged(defaults: Defaults, dag: IngestionDag | DbtDag) -> dict[str, object]:
    payload = defaults.model_dump()
    extra = dag.model_dump()
    payload.update(extra)
    return payload


def render(payload: dict[str, object], template_dir: Path) -> str:
    env = environment(template_dir)
    template_name = payload["template"]
    if not isinstance(template_name, str):
        raise ValueError("template")
    filename = f"{template_name}.py.j2"
    template = env.get_template(filename)
    return template.render(payload)


def rendered_dags(config_dir: Path, template_dir: Path) -> dict[str, str]:
    rendered: dict[str, str] = {}
    ingestion_path = config_dir / "ingestion.yaml"
    dbt_path = config_dir / "dbt.yaml"
    ingestion = load_ingestion(ingestion_path)
    dbt = load_dbt(dbt_path)
    for dag in ingestion.dags:
        payload = merged(ingestion.defaults, dag)
        name = f"{dag.dag_id}.py"
        rendered[name] = render(payload, template_dir)
    for dag in dbt.dags:
        payload = merged(dbt.defaults, dag)
        name = f"{dag.dag_id}.py"
        rendered[name] = render(payload, template_dir)
    return rendered


def reconcile_dags(output_dir: Path, rendered: dict[str, str]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    existing = output_dir.glob("*.py")
    for path in existing:
        if path.name not in rendered:
            path.unlink()
    for name, text in rendered.items():
        path = output_dir / name
        path.write_text(text, encoding="utf-8")


def generate() -> None:
    root = project_root()
    config_dir = root / "config"
    template_dir = root / "templates"
    output_dir = root / "dags"
    rendered = rendered_dags(config_dir, template_dir)
    reconcile_dags(output_dir, rendered)


def main() -> None:
    generate()


if __name__ == "__main__":
    main()
