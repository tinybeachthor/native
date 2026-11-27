import json

from typer.testing import CliRunner

from native.cli import app

from .conftest import FIXTURES

runner = CliRunner()


def test_inspect_outputs_contracts():
    result = runner.invoke(app, ["inspect", str(FIXTURES / "browser.ftl"), "-l", "sk-SK"])
    assert result.exit_code == 0, result.output
    data = {item["id"]: item for item in json.loads(result.stdout)}
    item = data["downloads-remaining"]
    assert item["contract"]["selects"][0]["kind"] == "plural"
    assert item["targets"]["sk-SK"][0]["required"] == ["one", "few", "other"]


def test_inspect_reports_junk():
    result = runner.invoke(app, ["inspect", str(FIXTURES / "junk.ftl")])
    assert result.exit_code == 1
    assert "junk.ftl:3:" in result.stderr
