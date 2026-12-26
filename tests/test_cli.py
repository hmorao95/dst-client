"""This module tests the ``dst`` command line (python-fire), driven through ``main``."""

from __future__ import annotations  # For postponed evaluation of annotations

import io  # For reading CSV output
from pathlib import Path  # For the expected output path

import pandas as pd  # For reading CSV output as frames
import pytest  # For raises and monkeypatching
import responses  # For mocking the HTTP API

from dst.cli import (
    _flatten,  # For the argument flattener under test
    _selection,  # For the selection parser under test
    _utf8_pipes,  # For the UTF-8 stream switch under test
    _whole,  # For the whole-number check under test
    cli,  # For the console-script entry point
    main,  # For running commands
)
from tests.conftest import (
    BASE,  # For the mocked base URL
    add_body,  # For registering non-JSON answers
    add_json,  # For registering JSON answers
    raw,  # For recorded answer bytes
    sent,  # For reading the request bodies sent
)


def _read(out: str) -> pd.DataFrame:
    """This function parses CSV output, keeping text columns as text."""
    return pd.read_csv(io.StringIO(out), dtype=str)


def test_flatten_joins_fire_tuples():
    """This function checks that Fire's reading of ``A,B`` as a tuple is joined back."""
    assert _flatten(("A", ("B", 1), ["C"])) == ["A", "B,1", "C"]


def test_selection_arguments():
    """This function checks that ``CODE=values`` arguments make a selection; others are refused."""
    assert _selection(("OMRÅDE=000,101", ("Tid=2024K1", "2024K2"))) == {
        "OMRÅDE": "000,101",
        "Tid": "2024K1,2024K2",
    }
    for bad in ("Tid", "=1", "Tid="):
        with pytest.raises(ValueError, match="CODE=values"):
            _selection((bad,))


@pytest.mark.parametrize("bad", ["7", 7.5, True])
def test_whole_numbers(bad):
    """This function checks that only a whole number is accepted."""
    with pytest.raises(ValueError, match="past-days"):
        _whole(bad, "past-days")


@responses.activate
def test_subjects(capsys):
    """This function checks that ``dst subjects`` prints the top level as CSV."""
    add_json("subjects", "subjects")
    out = main(["subjects"])
    frame = _read(out)
    assert frame["id"].tolist()[:2] == ["1", "2"]
    assert "Labour and income" in capsys.readouterr().out


@responses.activate
def test_subjects_recursive_from_ids():
    """This function checks that subject codes and ``--recursive`` go to the API."""
    add_json("subjects", "subjects_tree_2")
    main(["subjects", "2", "--recursive", "--omit-inactive"])
    body = sent()
    assert body["subjects"] == ["2"]
    assert body["recursive"] is True
    assert body["omitInactiveSubjects"] is True


@responses.activate
@pytest.mark.parametrize("codes", [["3,4"], ["3", "4"], ["3,", "4"]])
@pytest.mark.parametrize("command", ["subjects", "tables"])
def test_subject_codes_by_comma_or_space(command, codes):
    """This function checks that ``3,4`` and ``3 4`` both send two subject codes."""
    add_json(command, "subjects" if command == "subjects" else "tables_subject_3")
    main([command, *codes])
    assert sent()["subjects"] == ["3", "4"]


@responses.activate
def test_tables_search_and_days():
    """This function checks that ``--search`` stays text; ``--past-days`` must be whole."""
    add_json("tables", "tables_subject_3")
    out = main(["tables", "3", "--search", "demand, supply", "--include-inactive"])
    assert _read(out)["id"].tolist() == ["NAN1", "VNAN1"]
    add_json("tables", "tables_past_days")
    out = main(["tables", "--past-days", "1"])
    assert sent()["pastDays"] == 1
    with pytest.raises(SystemExit):
        main(["tables", "--past-days", "x"])


@responses.activate
def test_info_variables_values():
    """This function checks metadata in brief, the variables and one variable's values."""
    add_json("tableinfo", "tableinfo_folk1a")
    info = main(["info", "FOLK1A"])
    assert info["text"] == "Population at the first day of the quarter"
    assert info["OMRÅDE"] == "region (3 values; optional)"
    assert info["Tid"] == "time (4 values; time)"
    assert info["updated"] == "2026-11-10T08:00:00"
    assert _read(main(["variables", "FOLK1A"]))["id"].tolist()[-1] == "Tid"
    assert _read(main(["values", "FOLK1A", "KØN"]))["text"].tolist() == [
        "Total",
        "Men",
        "Women",
    ]


@responses.activate
def test_info_required_variable():
    """This function checks that a variable that cannot be eliminated is marked required."""
    add_json("tableinfo", "tableinfo_nan1")
    info = main(["info", "NAN1"])
    assert info["TRANSAKT"].endswith("required)")


@responses.activate
def test_data():
    """This function checks that ``dst data`` sends the selection and prints tidy CSV."""
    add_json("data", "data_folk1a")
    out = main(["data", "FOLK1A", "OMRÅDE=000,101", "KØN=1,2", "Tid=2024K1"])

    assert sent()["variables"] == [
        {"code": "OMRÅDE", "values": ["000", "101"]},
        {"code": "KØN", "values": ["1", "2"]},
        {"code": "Tid", "values": ["2024K1"]},
    ]
    frame = _read(out)
    assert frame["OMRÅDE"].tolist() == ["000", "000", "101", "101"]
    assert frame["date"].tolist()[0] == "2024-01-01"


@responses.activate
def test_data_bulk_wide_file_holds_the_zeros(tmp_path):
    """This function checks that a combination the BULK answer lacks is 0 in the file, and ``..`` empty."""
    add_json("tableinfo", "tableinfo_nan1")
    add_body(
        "data",
        b"TRANSAKT;PRISENHED;TID;INDHOLD\r\nB1GQK;V_M;1966;5\r\nB1GQK;V_C;1966;..\r\n",
    )
    out = tmp_path / "wide.csv"
    selection = ["TRANSAKT=B1GQK", "PRISENHED=V_M,V_C,LAN_M", "Tid=1966"]
    main(["data", "NAN1", *selection, "--bulk", "--wide", "--out", str(out)])
    assert out.read_text("utf-8").splitlines() == [
        "date,period,B1GQK.LAN_M,B1GQK.V_C,B1GQK.V_M",
        "1966-01-01,1966,0.0,,5.0",
    ]


@responses.activate
@pytest.mark.parametrize(
    "command",
    [
        ["data", "FOLK1A", "OMRÅDE=000,101", "KØN=1,2", "Tid=2024K1"],
        ["variables", "FOLK1A"],
    ],
)
def test_printed_table_has_no_blank_lines(command, capsys):
    """This function checks that a table prints with plain line ends and no empty line, on every system."""
    add_json("data", "data_folk1a")
    add_json("tableinfo", "tableinfo_folk1a")
    main(command)
    out = capsys.readouterr().out
    assert "\r" not in out
    assert "\n\n" not in out
    assert out.count("\n") == {"data": 5, "variables": 6}[command[0]]


@responses.activate
@pytest.mark.parametrize("command", [["data"], ["download", "f.csv"]])
@pytest.mark.parametrize("again", ["OMRÅDE=101", "område=101", "OMRÅDE = 101"])
def test_a_variable_given_twice(command, again, capsys):
    """This function checks that a second ``CODE=values`` for a variable is an error that says what to write."""
    with pytest.raises(SystemExit) as info:
        main([*command, "FOLK1A", "OMRÅDE=000", "Tid=2024K1", again])
    assert info.value.code == 1
    assert "OMRÅDE=000,101" in capsys.readouterr().err
    assert len(responses.calls) == 0


@responses.activate
def test_data_flags_and_out(tmp_path, monkeypatch):
    """This function checks bare flags before the table, and that ``--out`` writes a file under outputs/."""
    monkeypatch.chdir(tmp_path)
    add_json("data", "data_folk1a")
    status = main(
        [
            "data",
            "--wide",
            "--no-labels",
            "FOLK1A",
            "OMRÅDE=000,101",
            "KØN=1,2",
            "Tid=(1)",
            "--out",
            "f.csv",
        ]
    )
    assert status == f"Wrote 1 rows to {Path('outputs') / 'f.csv'}"
    written = pd.read_csv(tmp_path / "outputs" / "f.csv", dtype=str)
    assert written.columns.tolist() == [
        "date",
        "period",
        "000.1",
        "000.2",
        "101.1",
        "101.2",
    ]


@responses.activate
def test_data_bulk():
    """This function checks that ``--bulk`` asks for BULK after the table's metadata."""
    add_json("tableinfo", "tableinfo_nan1")
    add_body("data", raw("bulk_nan1.csv"))
    out = main(["data", "NAN1", "TRANSAKT=*", "PRISENHED=*", "Tid=1966", "--bulk"])
    assert sent()["format"] == "BULK"
    assert len(_read(out)) == 186


@responses.activate
def test_download(tmp_path):
    """This function checks that ``dst download`` streams the raw answer to a file."""
    add_body("data", raw("csv_folk1a.csv"))
    target = tmp_path / "raw.csv"
    status = main(
        [
            "download",
            str(target),
            "FOLK1A",
            "OMRÅDE=000,101",
            "Tid=2024K1",
            "--fmt",
            "csv",
        ]
    )
    assert status == f"Wrote 417 bytes to {target}"
    assert sent()["format"] == "CSV"


@responses.activate
def test_download_that_breaks_off(tmp_path, capsys):
    """This function checks that a cut answer exits 1 and leaves the earlier file as it was."""
    target = tmp_path / "raw.csv"
    target.write_bytes(b"earlier")
    responses.add(
        responses.POST,
        f"{BASE}/data",
        body=raw("csv_folk1a.csv")[:100],
        headers={"Content-Length": "417"},
        content_type="text/csv; charset=utf-8",
    )
    with pytest.raises(SystemExit) as info:
        main(["download", str(target), "FOLK1A", "Tid=2024K1", "--fmt", "csv"])
    assert info.value.code == 1
    assert "Error: " in capsys.readouterr().err
    assert target.read_bytes() == b"earlier"


@responses.activate
def test_errors_exit_1(capsys):
    """This function checks that an API refusal prints one line and exits 1."""
    add_json("tableinfo", "error_table", status=400)
    with pytest.raises(SystemExit) as info:
        main(["info", "NOPE99"])
    assert info.value.code == 1
    assert "Error: StatBank request to" in capsys.readouterr().err


def test_bad_language_exits_1(capsys):
    """This function checks that an invalid flag value is an expected error."""
    with pytest.raises(SystemExit):
        main(["--lang", "de", "subjects"])
    assert "lang must be one of" in capsys.readouterr().err


@responses.activate
def test_cache_flags(tmp_path):
    """This function checks that ``--cache-dir`` caches; ``--no-cache`` overrides it."""
    add_json("subjects", "subjects")
    main(["--cache-dir", str(tmp_path), "subjects"])
    main(["--cache-dir", str(tmp_path), "subjects"])
    assert len(responses.calls) == 1
    main(["--cache-dir", str(tmp_path), "--no-cache", "subjects"])
    assert len(responses.calls) == 2


@responses.activate
def test_cli_entry_point_returns_none(monkeypatch):
    """This function checks that the console script returns None, so a success exits 0."""
    add_json("subjects", "subjects")
    monkeypatch.setattr("sys.argv", ["dst", "subjects"])
    assert cli() is None


def test_utf8_pipes(tmp_path, monkeypatch):
    """This function checks that redirected output is switched to UTF-8."""
    with (tmp_path / "out.txt").open("w", encoding="cp1252") as piped:
        monkeypatch.setattr("sys.__stdout__", piped)
        monkeypatch.setattr("sys.__stderr__", None)
        _utf8_pipes()
        assert piped.encoding == "utf-8"


def test_module_entry_point_runs_cli():
    """This function checks that ``python -m dst`` runs the same ``cli`` as the console script."""
    import dst.__main__ as module_main  # For the __main__ module

    assert module_main.cli is cli
