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


def test_translate_show_prompt_makes_no_api_call():
    result = runner.invoke(
        app, ["translate", str(FIXTURES / "browser.ftl"), "-l", "sk-SK", "--show-prompt"]
    )
    assert result.exit_code == 0, result.output
    assert "--- system (translate-v4) ---" in result.stdout
    assert "  .gender: one of feminine, masculine" in result.stdout
    assert "Translate the Fluent entry `-brand-short-name` into: sk-SK." in result.stdout


def test_translate_offline_with_empty_cache_fails_cleanly(tmp_path):
    result = runner.invoke(
        app,
        [
            "translate",
            str(FIXTURES / "browser.ftl"),
            "-l",
            "sk-SK",
            "--offline",
            "--cache",
            str(tmp_path / "c.sqlite"),
            "--out",
            str(tmp_path / "out"),
        ],
    )
    assert result.exit_code == 1
    assert "15 entries, 0 ok, 15 failed" in result.stdout
    assert "CacheMissError" in result.stderr
    assert (tmp_path / "out" / "sk-SK" / "browser.ftl").read_text() == ""


def test_translate_rejects_unknown_locale():
    result = runner.invoke(app, ["translate", str(FIXTURES / "browser.ftl"), "-l", "fr-FR"])
    assert result.exit_code == 2


def test_inspect_reports_junk():
    result = runner.invoke(app, ["inspect", str(FIXTURES / "junk.ftl")])
    assert result.exit_code == 1
    assert "junk.ftl:3:" in result.stderr


def test_translate_abort_leaves_output_untouched(tmp_path, monkeypatch):
    import anthropic

    from native.providers.claude import ClaudeProvider

    from .fakes import api_error

    def no_credit(self, payload):
        raise api_error(anthropic.BadRequestError, 400, "Your credit balance is too low.")

    monkeypatch.setattr(ClaudeProvider, "execute", no_credit)
    existing = tmp_path / "out" / "sk-SK" / "browser.ftl"
    existing.parent.mkdir(parents=True)
    existing.write_text("newtab-welcome = Vitajte\n")

    result = runner.invoke(
        app,
        [
            "translate",
            str(FIXTURES / "browser.ftl"),
            "-l",
            "sk-SK",
            "--cache",
            str(tmp_path / "c.sqlite"),
            "--out",
            str(tmp_path / "out"),
        ],
    )
    assert result.exit_code == 1
    assert result.stderr.count("Your credit balance is too low.") == 1
    assert result.stderr.startswith("Aborted, no files written: BadRequestError (400)")
    assert existing.read_text() == "newtab-welcome = Vitajte\n"


def test_check_clean_reference():
    result = runner.invoke(
        app,
        ["check", str(FIXTURES / "browser.ftl"), str(FIXTURES / "sk-browser.ftl"), "-l", "sk-SK"],
    )
    assert result.exit_code == 0, result.output
    assert "15 entries checked, 0 missing; 0 errors, 0 warnings" in result.stderr


def test_check_reports_errors(tmp_path):
    target = tmp_path / "sk.ftl"
    target.write_text("newtab-welcome = Vitajte\naccount-greeting = Ahoj, { $name }!\n")
    result = runner.invoke(
        app, ["check", str(FIXTURES / "browser.ftl"), str(target), "-l", "sk-SK", "--json"]
    )
    assert result.exit_code == 1
    issues = json.loads(result.stdout)
    assert {i["rule_id"] for i in issues} == {"ftl.variables"}
    assert "2 entries checked, 13 missing; 2 errors, 0 warnings" in result.stderr


def test_translate_writes_qa_report(tmp_path, monkeypatch):
    from native.providers import ProviderResult
    from native.providers.claude import ClaudeProvider

    from .fakes import echo_source, locales_of, source_of

    def echo(self, payload):
        fake = {
            "user": payload["messages"][0]["content"],
            "schema": payload["output_config"]["format"]["schema"],
        }
        assert locales_of(fake) and source_of(fake)
        return ProviderResult(
            text=json.dumps({"translations": echo_source(fake)}),
            model="fake",
            stop_reason="end_turn",
            usage={"input_tokens": 1, "output_tokens": 1},
        )

    monkeypatch.setattr(ClaudeProvider, "execute", echo)
    out = tmp_path / "out"
    args = ["translate", str(FIXTURES / "browser.ftl"), "-l", "es-MX", "-l", "sk-SK"]
    result = runner.invoke(app, [*args, "--cache", str(tmp_path / "c.sqlite"), "--out", str(out)])
    assert result.exit_code == 1  # echoed English fails the Slovak plural rules
    assert "es-MX: 15 ok, 0 with warnings, 0 need review" in result.stdout
    assert "[sk-SK] error: [ftl.plural.coverage]" in result.stderr
    report = json.loads((out / "browser.qa.json").read_text())
    assert report["summary"]["es-MX"]["ok"] == 15
    assert "downloads-remaining =" not in (out / "sk-SK" / "browser.ftl").read_text()
    assert "downloads-remaining =" in (out / "es-MX" / "browser.ftl").read_text()
