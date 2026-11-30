import json
from pathlib import Path

from erp_agent.api.main import app
from erp_agent.contracts.exposure import ExposureReport
from erp_agent.contracts.messages import TaskMessage, TaskResult

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "docs" / "schemas"


def build_schemas() -> dict[str, object]:
    return {
        "exposure-report-v1.schema.json": ExposureReport.model_json_schema(mode="serialization"),
        "mas-task-v1.schema.json": TaskMessage.model_json_schema(),
        "mas-result-v1.schema.json": TaskResult.model_json_schema(mode="serialization"),
        "openapi.json": app.openapi(),
    }


def render(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    for name, value in build_schemas().items():
        (SCHEMA_DIR / name).write_text(render(value), encoding="utf-8")
