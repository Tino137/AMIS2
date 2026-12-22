from pathlib import Path


def test_only_execution_gateway_module_calls_broker_submit() -> None:
    source_root = Path("src/amis")
    violations: list[str] = []
    for path in source_root.rglob("*.py"):
        if path.name == "execution.py":
            continue
        source = path.read_text(encoding="utf-8")
        if ".submit_order(" in source or "BrokerAdapter(" in source:
            violations.append(str(path))
    assert not violations, f"broker submission bypass detected: {violations}"


def test_strategy_modules_cannot_import_broker_adapters() -> None:
    strategy_root = Path("src/amis/strategies")
    if not strategy_root.exists():
        return
    violations: list[str] = []
    for path in strategy_root.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "BrokerAdapter" in source or "PaperBroker" in source or ".submit_order(" in source:
            violations.append(str(path))
    assert not violations, f"strategy has direct broker access: {violations}"
