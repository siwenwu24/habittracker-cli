"""Tests for the export command as invoked through the CLI."""

from habittracker import cli


def test_export_writes_a_csv(seeded_db, tmp_path, capsys):
    target = tmp_path / "out.csv"

    assert cli.main(["--db", str(seeded_db), "export", "-o", str(target)]) == 0

    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "habit,created_at,done_on"
    assert [line.split(",")[0] for line in lines[1:]] == ["read", "read", "unused"]
    assert [line.split(",")[2] for line in lines[1:]] == ["2024-01-01", "2024-01-02", ""]
    assert "exported 3 row(s)" in capsys.readouterr().out


def test_export_defaults_to_a_timestamped_name(seeded_db, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    assert cli.main(["--db", str(seeded_db), "export"]) == 0

    written = list(tmp_path.glob("habits-*.csv"))
    assert len(written) == 1
    assert written[0].name in capsys.readouterr().out
