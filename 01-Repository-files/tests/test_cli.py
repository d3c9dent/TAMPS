import json
from pathlib import Path

from tamps.cli import main


def test_cli_import_status_history_compare_export(tmp_path, monkeypatch,capsys):
    monkeypatch.setenv("TAMPS_HOME",str(tmp_path/"projects"))
    paper = tmp_path / "paper.tex"
    paper.write_text(r"\documentclass{article}\begin{document}Paper.\end{document}")
    assert main(["init",str(paper)]) == 0
    assert Path(capsys.readouterr().out.strip()).is_dir()
    for command in ("status", "inspect", "history", "watch"):
        assert main([command,"paper"]) == 0
        assert json.loads(capsys.readouterr().out)
    assert main(["compare","paper","--from","0","--to","0"]) == 0
    assert json.loads(capsys.readouterr().out)["to"] == 0
    assert main(["export","paper","--output",str(tmp_path/"out")]) == 0
    assert main(["pause","paper"]) == 0
    assert main(["stop","paper"]) == 0
    assert main(["init",str(paper)]) == 2
    assert main(["status","uninitialized"]) == 2


def test_cli_version_and_diagnostics(capsys):
    assert main(["doctor"]) == 0
    assert json.loads(capsys.readouterr().out)["version"] == "0.2.0"
