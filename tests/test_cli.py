import pytest
from conftest import KEY

from aiportal import cli
from aiportal.gateway import GatewayClient


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    # Never the owner's key file or data directory, never the real gateway.
    monkeypatch.setenv("AIPORTAL_GATEWAY_URL", "http://standin")
    monkeypatch.setenv("AIPORTAL_GATEWAY_KEY_FILE", str(tmp_path / "gateway.key"))
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AIPORTAL_ROSTER_FILE", raising=False)


@pytest.fixture
def standin_cli(monkeypatch, g, tmp_path):
    def make_client(settings):
        return GatewayClient("http://standin", KEY, transport=g.transport, call_log=tmp_path / "data" / "calls.jsonl")

    monkeypatch.setattr(cli, "make_client", make_client)
    return g


def test_probe_unknown_id_exits_1_without_a_call(standin_cli, capsys):
    assert cli.main(["probe", "no-such-model"]) == 1
    assert standin_cli.requests == []
    captured = capsys.readouterr()
    assert "no-such-model" in captured.err
    assert "Traceback" not in captured.err


def test_probe_prints_outcome_and_authorship(standin_cli, roster, capsys):
    editor = roster.get("gpt-oss-120b")
    routed_via = f"groq/{editor.upstream_ids[0]}"
    standin_cli.answer(editor.id, "ready", routed_via=routed_via, fallback_trail="ovh/x key1=rate_limited")

    assert cli.main(["probe", editor.id]) == 0

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[:5] == [
        "outcome=answered",
        "status=200",
        f"routed-via={routed_via}",
        "fallback-trail=ovh/x key1=rate_limited",
        "retry-at=none",
    ]
    assert lines[5].startswith("duration=")
    assert lines[6:] == ["authorship=ok"]
    assert KEY not in out

    standin_cli.answer(editor.id, "ready", routed_via="groq/some-other-model")
    assert cli.main(["probe", editor.id]) == 0
    assert "authorship=fail" in capsys.readouterr().out.splitlines()


def test_models_prints_counts(standin_cli, capsys):
    standin_cli.set_models(
        [
            {"id": "auto", "name": "Auto"},
            {"id": "glm-5.3", "execution_status": "ready"},
            {"id": "gpt-oss-120b", "execution_status": "cooling_down"},
            {"id": "not-on-the-roster", "execution_status": "ready"},
        ]
    )

    assert cli.main(["models"]) == 0

    assert capsys.readouterr().out.splitlines() == ["entries=4", "ready=2", "on-duty=glm-5.3"]


def test_missing_key_file_exits_1_without_traceback(tmp_path, capsys):
    assert cli.main(["models"]) == 1
    captured = capsys.readouterr()
    assert str(tmp_path / "gateway.key") in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""


def test_unwritable_data_dir_exits_1_without_traceback(monkeypatch, g, tmp_path, capsys):
    blocker = tmp_path / "a-file"
    blocker.write_text("")
    data_dir = blocker / "data"
    monkeypatch.setenv("AIPORTAL_DATA_DIR", str(data_dir))

    def make_client(settings):
        return GatewayClient("http://standin", KEY, transport=g.transport, call_log=settings.data_dir / "calls.jsonl")

    monkeypatch.setattr(cli, "make_client", make_client)

    assert cli.main(["probe", "gpt-oss-120b"]) == 1

    captured = capsys.readouterr()
    assert str(data_dir) in captured.err
    assert len(captured.err.splitlines()) == 1
    assert "Traceback" not in captured.err
    assert KEY not in captured.err
    assert captured.out == ""
    assert g.requests == []


def test_probe_without_an_answer_prints_no_authorship(standin_cli, capsys):
    standin_cli.refuse("gpt-oss-120b", retry_after_s=30)
    assert cli.main(["probe", "gpt-oss-120b"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "outcome=refused" in out
    assert out[-1] == "authorship=none"


def test_probe_answer_without_the_header_fails_authorship(standin_cli, capsys):
    standin_cli.omit_header("gpt-oss-120b", "ready")
    assert cli.main(["probe", "gpt-oss-120b"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "authorship=fail"
