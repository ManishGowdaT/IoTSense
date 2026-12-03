from pathlib import Path

import yaml

from app.main import app

HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def _operations(paths):
    return {
        f"{method.upper()} {path}"
        for path, item in paths.items()
        for method in HTTP_METHODS.intersection(item)
    }


def test_openapi_operations_match_fastapi():
    contract_path = Path(__file__).resolve().parents[1] / "openapi.yaml"
    contract = yaml.safe_load(contract_path.read_text(encoding="utf-8"))

    implemented = _operations(app.openapi()["paths"])
    documented = _operations(contract["paths"])

    missing = sorted(implemented - documented)
    unimplemented = sorted(documented - implemented)
    assert not (missing or unimplemented), (
        f"Implemented operations missing from openapi.yaml: {missing}\n"
        f"Documented operations missing from FastAPI: {unimplemented}"
    )

    implemented_plans = sorted(implemented & _operations(contract.get("x-planned-paths", {})))
    assert not implemented_plans, (
        f"Remove implemented operations from x-planned-paths: {implemented_plans}"
    )
