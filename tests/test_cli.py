import json

from croissant_laminate.cli import main


def test_bake_to_file(sample_dir, tmp_path, capsys):
    out = tmp_path / "croissant.jsonld"
    code = main(["bake", str(sample_dir), "--executor", "serial", "-o", str(out),
                 "--name", "Sample", "--keyword", "weather", "--keyword", "stations"])
    assert code == 0
    profile = json.loads(out.read_text())
    assert profile["name"] == "Sample" and profile["keywords"] == ["weather", "stations"]
    err = capsys.readouterr().err
    assert "10 files listed" in err


def test_bake_to_stdout(tmp_path, capsys):
    (tmp_path / "a.csv").write_text("x\n1\n2\n3\n")
    assert main(["bake", str(tmp_path), "--executor", "serial", "--validate", "never"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == tmp_path.name


def test_usage_errors(tmp_path, capsys):
    assert main(["bake", "--executor", "serial"]) == 2
    assert main(["bake", str(tmp_path / "missing"), "--executor", "serial"]) == 2
    assert main(["bake", "--db", "mysql://u@h/d", "--executor", "serial"]) == 2


def test_validate_command(sample_dir, tmp_path):
    out = tmp_path / "c.jsonld"
    main(["bake", str(sample_dir), "--executor", "serial", "-o", str(out), "--validate", "never"])
    assert main(["validate", str(out)]) == 0
