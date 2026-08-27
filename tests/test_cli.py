from habittracker import cli


def run(tmp_path, *argv):
    return cli.main(["--db", str(tmp_path / "cli.db")] + list(argv))


def test_add_then_list(tmp_path, capsys):
    assert run(tmp_path, "add", "read") == 0
    assert run(tmp_path, "done", "read", "--date", "2024-01-01") == 0
    assert run(tmp_path, "list") == 0

    out = capsys.readouterr().out
    assert "added habit: read" in out
    assert "read" in out


def test_list_with_no_habits(tmp_path, capsys):
    assert run(tmp_path, "list") == 0
    assert "no habits yet" in capsys.readouterr().out


def test_unknown_habit_exits_nonzero(tmp_path, capsys):
    assert run(tmp_path, "done", "ghost") == 1
    assert "no habit named" in capsys.readouterr().err


def test_no_command_prints_help(tmp_path, capsys):
    assert cli.main([]) == 1
    assert "usage:" in capsys.readouterr().out
