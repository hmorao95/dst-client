"""This module tests :class:`dst.DSTClient` against recorded answers."""

from __future__ import annotations  # For postponed evaluation of annotations

import base64  # For decoding cached answers
import errno  # For the number of a refusal
import gzip  # For a compressed answer
import itertools  # For the cells of a made-up table
import json  # For reading the cache file and request bodies
import os  # For telling Windows apart and finding its programs
import subprocess  # ruff: ignore[suspicious-subprocess-import] - for reading a file's access rights
from pathlib import Path  # For the paths of written files

import pandas as pd  # For missing-value checks
import pytest  # For raises and monkeypatching
import requests  # For the connection errors and a mocked request
import responses  # For mocking the HTTP API
from wrapkit.http import RateLimitError  # For checking refused rates
from wrapkit.testing import (
    FakeResponse,  # For a canned answer
    FakeSession,  # For a recording session
)

from dst import (
    BlockedError,  # For checking HTML answers
    CellLimitError,  # For checking cell-limit refusals
    DSTClient,  # For the client under test
    DSTHTTPError,  # For checking other refusals
    NotFoundError,  # For checking unknown tables and values
)
from dst.client import (
    CELL_LIMIT,  # For checking the documented cell limit
    _selection,  # For the request-body builder
    split_values,  # For the selection splitter
)
from tests.conftest import (
    BASE,  # For the mocked base URL
    add_body,  # For registering non-JSON answers
    add_json,  # For registering JSON answers
    load,  # For recorded JSON answers
    raw,  # For recorded answer bytes
    sent,  # For reading the request bodies sent
)

FOLK1A = {"OMRÅDE": "000,101", "KØN": ["1", "2"], "Tid": "2024K1"}
NAN1 = {"TRANSAKT": "*", "PRISENHED": "*", "Tid": "1966"}


# -- configuration -----------------------------------------------------------


def test_bad_language():
    """This function checks that only en and da are accepted."""
    with pytest.raises(ValueError, match="lang must be one of en, da"):
        DSTClient(lang="de")


def test_language_is_normalised():
    """This function checks that ``lang`` ignores case and blanks."""
    assert DSTClient(lang=" DA ").lang == "da"


def test_faster_than_the_limit_is_refused():
    """This function checks that asking for more than one request per second is an error."""
    with pytest.raises(RateLimitError):
        DSTClient(requests_per_second=5)


def test_caller_session_is_not_closed():
    """This function checks that a session passed in stays open after the client closes."""
    session = FakeSession()
    with DSTClient(session=session):
        pass
    assert not session.closed


def test_own_session_is_closed():
    """This function checks that a session the client created is closed with it."""
    with DSTClient() as client:
        session = client.session
        closed = []
        session.close = lambda: closed.append(True)
    assert closed == [True]


def test_repr():
    """This function checks that the repr names the language and the timeout."""
    assert repr(DSTClient(lang="da", timeout=5)) == "DSTClient(lang='da', timeout=5)"


def test_post_headers_replace_a_session_user_agent():
    """This function checks that every POST sends the client's User-Agent and a UTF-8 JSON body."""
    session = FakeSession(FakeResponse(json=load("subjects")))
    session.headers["User-Agent"] = "someone-else/1.0"
    client = DSTClient(session=session, base_url=f"{BASE}/")
    client.subjects()

    ((method, url, kwargs),) = session.calls
    assert (method, url) == ("POST", f"{BASE}/subjects")
    assert kwargs["headers"]["Content-Type"] == "application/json; charset=utf-8"
    assert "dst-client/" in kwargs["headers"]["User-Agent"]
    assert kwargs["timeout"] == pytest.approx(120.0)
    assert isinstance(kwargs["data"], bytes)
    assert "json" not in kwargs
    assert client.base_url == BASE


def test_cell_limit_constant():
    """This function checks the documented cell limit of non-streaming formats."""
    assert CELL_LIMIT == 1_000_000


# -- subjects and tables -------------------------------------------------------


@responses.activate
def test_subjects_top_level(client):
    """This function checks the top level of the subject tree, as POST JSON in English."""
    add_json("subjects", "subjects")
    subjects = client.subjects()

    assert [s.id for s in subjects][:3] == ["1", "2", "3"]
    assert subjects[0].description == "People"
    assert subjects[0].has_subjects
    assert sent() == {
        "recursive": False,
        "includeTables": False,
        "omitInactiveSubjects": False,
        "format": "JSON",
        "lang": "en",
    }
    assert (
        responses.calls[0]
        .request.headers["Content-Type"]
        .startswith("application/json")
    )
    assert "dst-client/" in responses.calls[0].request.headers["User-Agent"]


@responses.activate
def test_subjects_tree_with_tables(client):
    """This function checks a recursive tree with the tables of its leaves."""
    add_json("subjects", "subjects_tree_2")
    tree = client.subjects("2", recursive=True, include_tables=True)

    assert sent()["subjects"] == ["2"]
    leaf = tree[0].subjects[0].subjects[0]
    assert leaf.description == "Labour Force Survey (LFS)"
    assert leaf.tables[0].id == "AKU100K"
    assert leaf.tables[0].first_period == "2008Q1"
    assert leaf.tables[0].updated is not None


@responses.activate
def test_subjects_frame(client):
    """This function checks the tree flattened, parents before children."""
    add_json("subjects", "subjects_tree_2")
    frame = client.subjects_frame(["2"], recursive=True)

    assert frame.columns.tolist() == [
        "id",
        "description",
        "parent",
        "level",
        "active",
        "has_subjects",
    ]
    assert frame["id"].tolist()[:3] == ["2", "3429", "20318"]
    assert pd.isna(frame["parent"].iloc[0])
    assert frame["parent"].iloc[1] == "2"
    assert frame["level"].tolist()[:3] == [0, 1, 2]


@responses.activate
def test_tables_recently_updated(client):
    """This function checks that ``past_days`` asks for recently updated tables."""
    add_json("tables", "tables_past_days")
    frame = client.tables(past_days=1)

    assert sent() == {
        "includeInactive": False,
        "pastDays": 1,
        "format": "JSON",
        "lang": "en",
    }
    assert frame["id"].tolist() == ["DNVALD", "DNINDEX", "DNRENTD", "TURIST"]
    assert frame["updated"].dtype == "datetime64[ns]"
    assert frame["variables"].iloc[0] == "currency, type, time"
    assert frame["first_period"].iloc[0] == "1977M01D03"


@responses.activate
def test_tables_search_and_subjects(client):
    """This function checks that ``search`` filters the list here; ``subjects`` goes to the API."""
    add_json("tables", "tables_subject_3")
    frame = client.tables("3", search="demand SUPPLY", include_inactive=True)

    assert sent()["subjects"] == ["3"]
    assert sent()["includeInactive"] is True
    assert frame["id"].tolist() == ["NAN1", "VNAN1"]


@responses.activate
def test_tables_search_no_match(client):
    """This function checks that a search that matches nothing gives an empty frame."""
    add_json("tables", "tables_subject_3")
    assert client.tables(search="nothing-like-this").empty


@pytest.mark.parametrize("bad", [0, -1, 1.5, True])
def test_past_days_must_be_positive(client, bad):
    """This function checks that ``past_days`` is a whole number of days."""
    with pytest.raises(ValueError, match="past_days"):
        client.table_list(past_days=bad)


def test_empty_subject_codes(client):
    """This function checks that an empty subject list is an error, not a request for everything."""
    with pytest.raises(ValueError, match="at least one code"):
        client.subjects(" , ")


@responses.activate
def test_unexpected_list_answer(client):
    """This function checks that a list function answering an object is an error."""
    add_json("tables", {"oops": 1})
    with pytest.raises(ValueError, match="expected a list"):
        client.tables()


# -- table metadata ------------------------------------------------------------


@responses.activate
def test_tableinfo(client):
    """This function checks variables and values, that contacts are not kept and that each table takes one request."""
    add_json("tableinfo", "tableinfo_folk1a")
    info = client.tableinfo("folk1a")
    again = client.tableinfo("FOLK1A")

    assert again is info
    assert len(responses.calls) == 1
    assert sent() == {"table": "FOLK1A", "format": "JSON", "lang": "en"}
    assert info.text == "Population at the first day of the quarter"
    assert info.unit == "Number"
    assert info.suppressed_data_value == "0"
    assert info.documentation_url.startswith(
        "https://www.dst.dk/documentationofstatistics/"
    )
    assert info.footnote is None
    assert [v.id for v in info.variables] == [
        "OMRÅDE",
        "KØN",
        "ALDER",
        "CIVILSTAND",
        "Tid",
    ]
    assert info.time_variable.id == "Tid"
    assert info.variable("omrÅde").map == "denmark_municipality_07"
    assert info.variable("KØN").labels() == {"TOT": "Total", "1": "Men", "2": "Women"}
    assert not hasattr(info, "contacts")


@responses.activate
def test_tableinfo_unknown_variable(client):
    """This function checks that looking up a variable the table lacks names the ones it has."""
    add_json("tableinfo", "tableinfo_folk1a")
    with pytest.raises(KeyError, match="has no variable 'NOPE'"):
        client.tableinfo("FOLK1A").variable("NOPE")


@responses.activate
def test_variables_and_values(client):
    """This function checks the variables and one variable's values as frames."""
    add_json("tableinfo", "tableinfo_folk1a")
    variables = client.variables("FOLK1A")
    values = client.values("FOLK1A", "kØn")

    assert variables["id"].tolist() == ["OMRÅDE", "KØN", "ALDER", "CIVILSTAND", "Tid"]
    assert variables["elimination"].tolist() == [True, True, True, True, False]
    assert variables["time"].tolist() == [False, False, False, False, True]
    assert variables["n_values"].tolist() == [3, 3, 3, 5, 4]
    assert values.to_dict("records")[0] == {"id": "TOT", "text": "Total"}


@responses.activate
def test_values_unknown_variable(client):
    """This function checks that an unknown variable is a ValueError."""
    add_json("tableinfo", "tableinfo_folk1a")
    with pytest.raises(ValueError, match="no variable"):
        client.values("FOLK1A", "NOPE")


@responses.activate
def test_tableinfo_not_an_object(client):
    """This function checks that a tableinfo answer that is not an object is an error."""
    add_json("tableinfo", [1, 2])
    with pytest.raises(ValueError, match="not an object"):
        client.tableinfo("FOLK1A")


def test_blank_table(client):
    """This function checks that a blank table code is refused before any request."""
    with pytest.raises(ValueError, match="table code"):
        client.tableinfo("  ")


# -- data ------------------------------------------------------------------------


@responses.activate
def test_data_jsonstat(client):
    """This function checks codes, labels, the period and its date, value, unit and status."""
    add_json("data", "data_folk1a")
    frame = client.data("folk1a", FOLK1A)

    assert sent() == {
        "table": "FOLK1A",
        "format": "JSONSTAT",
        "variables": [
            {"code": "OMRÅDE", "values": ["000", "101"]},
            {"code": "KØN", "values": ["1", "2"]},
            {"code": "Tid", "values": ["2024K1"]},
        ],
        "lang": "en",
    }
    # The body goes out as UTF-8 with the Danish letters unescaped.
    request_body = responses.calls[0].request.body
    assert isinstance(request_body, bytes)
    assert "OMRÅDE".encode() in request_body
    assert frame.columns.tolist() == [
        "date",
        "OMRÅDE",
        "OMRÅDE_label",
        "KØN",
        "KØN_label",
        "period",
        "value",
        "unit",
        "status",
    ]
    first = frame.iloc[0]
    assert first["date"] == pd.Timestamp("2024-01-01")
    assert first["OMRÅDE_label"] == "All Denmark"
    assert first["KØN_label"] == "Men"
    assert first["period"] == "2024K1"
    assert first["value"] == pytest.approx(2963691.0)
    assert first["unit"] == "Number"
    assert pd.isna(first["status"])
    assert frame["OMRÅDE"].tolist() == ["000", "000", "101", "101"]
    assert frame["value"].dtype == "float64"


@responses.activate
def test_data_without_labels(client):
    """This function checks that ``labels=False`` keeps only the codes."""
    add_json("data", "data_folk1a")
    frame = client.data("FOLK1A", FOLK1A, labels=False)
    assert frame.columns.tolist() == [
        "date",
        "OMRÅDE",
        "KØN",
        "period",
        "value",
        "unit",
        "status",
    ]


@responses.activate
def test_data_missing_values_keep_their_status(client):
    """This function checks that ``null`` values are NaN, with the API's ``..`` in ``status``."""
    add_json("data", "data_nan1")
    frame = client.data("NAN1", NAN1)

    gdp = frame[(frame["TRANSAKT"] == "B1GQK")].set_index("PRISENHED")
    assert gdp.loc["V_M", "value"] == pytest.approx(82.4)
    assert pd.isna(gdp.loc["L_V", "value"])
    assert gdp.loc["L_V", "status"] == ".."
    assert pd.isna(frame["unit"]).all()  # NAN1's unit is "-"
    assert frame["date"].eq(pd.Timestamp("1966-01-01")).all()


@responses.activate
def test_data_daily_codes(client):
    """This function checks that daily codes (``2026M12D08``) become their day, on a GET-recorded answer."""
    add_json("data", "data_dnvald")
    frame = client.data("DNVALD", {"VALUTA": "USD", "KURTYP": "KBH", "Tid": "(-n+3)"})

    assert sent()["variables"][2] == {"code": "Tid", "values": ["(-n+3)"]}
    assert frame["date"].tolist() == [
        pd.Timestamp("2026-12-08"),
        pd.Timestamp("2026-12-09"),
        pd.Timestamp("2026-12-10"),
    ]
    assert frame["value"].tolist() == [689.09, 686.97, 688.53]


@responses.activate
def test_data_monthly_wide(client):
    """This function checks ``wide=True``: one column per series, named by its codes."""
    add_json("data", "data_pris111")
    frame = client.data("PRIS111", {"ENHED": "*", "Tid": "2024M01,2024M02"}, wide=True)

    assert frame.columns.tolist() == ["date", "period", "100", "200", "300"]
    assert frame["date"].tolist() == [
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-02-01"),
    ]
    assert frame["period"].tolist() == ["2024M01", "2024M02"]


@responses.activate
def test_data_wide_several_variables(client):
    """This function checks that series names join the codes of every variable with dots."""
    add_json("data", "data_folk1a")
    frame = client.data("FOLK1A", FOLK1A, wide=True)
    assert frame.columns.tolist() == [
        "date",
        "period",
        "000.1",
        "000.2",
        "101.1",
        "101.2",
    ]
    assert frame["000.1"].iloc[0] == pytest.approx(2963691.0)


@responses.activate
def test_data_wide_no_variables(client):
    """This function checks that with every variable but time eliminated, the single column is ``value``."""
    payload = load("data_folk1a")
    dims = payload["dataset"]["dimension"]
    for name in ("OMRÅDE", "KØN"):
        del dims[name]
    dims["id"] = ["ContentsCode", "Tid"]
    dims["size"] = [1, 1]
    payload["dataset"]["value"] = [5961249]
    add_json("data", payload)
    frame = client.data("FOLK1A", {"Tid": "2024K1"}, wide=True)
    assert frame.columns.tolist() == ["date", "period", "value"]
    assert frame["value"].tolist() == [5961249.0]


@responses.activate
def test_data_without_time_selection_logs(client, caplog):
    """This function checks a query with no time selection: the API's latest period, noted at DEBUG."""
    add_json("data", "data_folk1a")
    with caplog.at_level("DEBUG", logger="dst"):
        client.data("FOLK1A", {"OMRÅDE": "000,101", "KØN": "1,2"})
    assert "No time selection for FOLK1A" in caplog.text


@responses.activate
def test_data_empty(client):
    """This function checks that an answer without cells gives an empty frame with the tidy columns."""
    payload = load("data_folk1a")
    dims = payload["dataset"]["dimension"]
    dims["Tid"]["category"] = {"index": {}, "label": {}}
    dims["size"] = [2, 2, 1, 0]
    payload["dataset"]["value"] = []
    add_json("data", payload)
    add_json("data", payload)
    frame = client.data("FOLK1A", FOLK1A)
    assert frame.empty
    assert frame.columns.tolist()[-3:] == ["value", "unit", "status"]
    wide = client.data("FOLK1A", FOLK1A, wide=True)
    assert wide.columns.tolist() == ["date", "period"]


@responses.activate
def test_data_as_polars(client):
    """This function checks that ``as_polars=True`` returns a polars frame."""
    add_json("data", "data_folk1a")
    frame = client.data("FOLK1A", FOLK1A, as_polars=True)
    assert frame.shape == (4, 9)


@responses.activate
def test_data_bulk(client):
    """This function checks BULK: codes in a semicolon text, labels from tableinfo, ``..`` kept."""
    add_json("tableinfo", "tableinfo_nan1")
    add_body("data", raw("bulk_nan1.csv"))
    frame = client.data("NAN1", NAN1, bulk=True)

    body = sent()
    assert body["format"] == "BULK"
    assert body["valuePresentation"] == "Code"
    assert len(frame) == 186
    gdp = frame[frame["TRANSAKT"] == "B1GQK"].set_index("PRISENHED")
    assert gdp.loc["LAN_M", "value"] == pytest.approx(760.0)
    assert (
        gdp.loc["LAN_M", "PRISENHED_label"]
        == "2020-prices, chained values, (bill. DKK.)"
    )
    assert gdp.loc["L_V", "status"] == ".."
    assert pd.isna(gdp.loc["L_V", "value"])
    assert frame["period"].eq("1966").all()


@responses.activate
@pytest.mark.parametrize("wide", [False, True])
def test_bulk_matches_jsonstat(client, wide):
    """This function checks that the same selection gives the same values in either format."""
    add_json("data", "data_nan1")
    add_json("tableinfo", "tableinfo_nan1")
    add_body("data", raw("bulk_nan1.csv"))
    via_json = client.data("NAN1", NAN1, wide=wide)
    via_bulk = client.data("NAN1", NAN1, bulk=True, wide=wide)
    pd.testing.assert_frame_equal(via_json, via_bulk)


@responses.activate
def test_bulk_needs_every_variable(client):
    """This function checks that BULK cannot eliminate a variable: the missing ones are named."""
    add_json("tableinfo", "tableinfo_nan1")
    with pytest.raises(ValueError, match="missing: PRISENHED"):
        client.data("NAN1", {"TRANSAKT": "*", "Tid": "1966"}, bulk=True)


@responses.activate
def test_bulk_unknown_column(client):
    """This function checks that a BULK column the table lacks is an error."""
    add_json("tableinfo", "tableinfo_nan1")
    add_body("data", b"TRANSAKT;NOPE;PRISENHED;TID;INDHOLD\r\nB1GQK;x;V_M;1966;1\r\n")
    with pytest.raises(ValueError, match="unknown column 'NOPE'"):
        client.data("NAN1", NAN1, bulk=True)


@responses.activate
def test_bulk_unit(client):
    """This function checks that a table with one unit puts it in ``unit``."""
    info = load("tableinfo_nan1")
    info["unit"] = "bill. DKK"
    add_json("tableinfo", info)
    add_body("data", raw("bulk_nan1.csv"))
    frame = client.data("NAN1", NAN1, bulk=True)
    assert frame["unit"].eq("bill. DKK").all()


# A made-up table of three variables, three regions, two states and three quarters.
AREAS = ["000", "101", "102"]
STATES = ["E", "F"]
QUARTERS = ["2024K1", "2024K2", "2024K3"]
MADE_UP = {"OMRÅDE": AREAS, "CIVILSTAND": STATES, "Tid": QUARTERS}
EVERYTHING = dict.fromkeys(MADE_UP, "*")


def serve_table(
    cells: dict[tuple[str, str, str], float | None], left_out: str | None = "0"
) -> None:
    """
    This function serves the made-up table, answering a data request as the API does.

    JSON-stat holds every cell asked for; BULK leaves out those whose value is
    0, and sends ``..`` for a missing one.

    Args:
        cells: The cells that are not 0: region, state and quarter to the
            value, ``None`` for a missing one.
        left_out: The table's ``suppressedDataValue``.
    """
    variables = [
        {
            "id": code,
            "text": code.lower(),
            "elimination": False,
            "time": code == "Tid",
            "values": [{"id": v, "text": f"label {v}"} for v in values],
        }
        for code, values in MADE_UP.items()
    ]
    info = {"id": "MADEUP", "text": "Made up", "unit": "-", "variables": variables}
    add_json("tableinfo", {**info, "suppressedDataValue": left_out})

    def answer(request: requests.PreparedRequest) -> tuple[int, dict[str, str], bytes]:
        """This function answers one data request with the cells it asks for."""
        body = json.loads(request.body or b"")
        asked = {v["code"].casefold(): v["values"] for v in body["variables"]}
        chosen = [
            {"*": codes, "(-n+2)": codes[-2:]}.get(asked[code][0], asked[code])
            for code, codes in ((c.casefold(), v) for c, v in MADE_UP.items())
        ]
        cube = {key: cells.get(key, 0) for key in itertools.product(*chosen)}
        if body["format"] == "BULK":
            lines = [
                ";".join([*key, ".." if value is None else str(value)])
                for key, value in cube.items()
                if value != 0
            ]
            text = "\r\n".join([";".join([*MADE_UP, "INDHOLD"]).upper(), *lines, ""])
        else:
            names = dict(zip(MADE_UP, chosen, strict=True))
            dimension = {
                code: {"category": {"index": codes}} for code, codes in names.items()
            }
            shape = {"id": list(names), "size": [len(c) for c in names.values()]}
            dataset = {
                "dimension": {**dimension, **shape, "role": {"time": ["Tid"]}},
                "value": list(cube.values()),
            }
            text = json.dumps({"dataset": dataset})
        return 200, {}, text.encode("utf-8")

    responses.add_callback(responses.POST, f"{BASE}/data", callback=answer)


# Region 000 has a value everywhere but one zero (E in the second quarter) and
# one missing cell (F in the first); 101 is 0 for E throughout; 102 is 0 for
# both states; the third quarter is 0 in every series.
MIXED: dict[tuple[str, str, str], float | None] = {
    ("000", "E", "2024K1"): 5,
    ("000", "F", "2024K1"): None,
    ("000", "F", "2024K2"): 7,
    ("101", "F", "2024K1"): 1,
}


@responses.activate
@pytest.mark.parametrize(
    "selection",
    [
        EVERYTHING,
        {"OMRÅDE": "000,101", "CIVILSTAND": ["E", "F"], "Tid": "2024K1,2024K2"},
        {"OMRÅDE": "000", "CIVILSTAND": "E", "Tid": "*"},
        {"OMRÅDE": "102", "CIVILSTAND": "*", "Tid": "*"},
        {"tid": "*", "område": "101", "civilstand": "E"},
    ],
    ids=["all", "codes", "one series", "zeros only", "lower-case variables"],
)
def test_bulk_wide_matches_jsonstat(client, selection):
    """This function checks that a wide table is the same with and without ``bulk``: zeros are 0, missing cells NaN."""
    serve_table(MIXED)
    plain = client.data("MADEUP", selection, wide=True)
    bulk = client.data("MADEUP", selection, bulk=True, wide=True)
    pd.testing.assert_frame_equal(bulk, plain)


@responses.activate
def test_bulk_wide_zero_and_missing(client):
    """This function checks the cells of a wide BULK table one by one."""
    serve_table(MIXED)
    frame = client.data("MADEUP", EVERYTHING, bulk=True, wide=True)
    assert frame["period"].tolist() == QUARTERS
    assert frame["000.E"].tolist() == [5, 0, 0]
    assert frame["000.F"].fillna(-1).tolist() == [-1, 7, 0]
    assert frame["102.F"].tolist() == [0, 0, 0]
    assert frame.shape == (3, 8)


@responses.activate
def test_bulk_long_leaves_zeros_out(client):
    """This function checks that the long table still holds the rows of the answer only."""
    serve_table(MIXED)
    assert len(client.data("MADEUP", EVERYTHING, bulk=True)) == len(MIXED)


@responses.activate
def test_bulk_wide_rule_for_the_periods(client):
    """This function checks that with a rule such as ``(-n+2)`` the periods are those of the answer."""
    serve_table(MIXED)
    asked = {**EVERYTHING, "Tid": "(-n+2)"}
    frame = client.data("MADEUP", asked, bulk=True, wide=True)
    assert frame["period"].tolist() == ["2024K2"]
    assert frame["000.F"].tolist() == [7]
    assert frame["101.F"].tolist() == [0]
    # A period given by its code next to the rule is there all the same.
    asked["Tid"] = "(-n+2),2024K3"
    frame = client.data("MADEUP", asked, bulk=True, wide=True)
    assert frame["period"].tolist() == ["2024K2", "2024K3"]


@responses.activate
def test_bulk_wide_recorded_answer(client):
    """This function checks the recorded table without two of its rows, as if they were 0."""
    rows = raw("bulk_nan1.csv").splitlines(keepends=True)
    kept = [r for r in rows if not r.startswith((b"B1GQK;LAN_C;", b"B1GQK;V_C;"))]
    assert len(kept) == len(rows) - 2
    payload = load("data_nan1")
    dimension = payload["dataset"]["dimension"]
    units = dimension["PRISENHED"]["category"]["index"]
    # The two cells, both of the first transaction (B1GQK) and the only year.
    for unit in ("LAN_C", "V_C"):
        payload["dataset"]["value"][units[unit]] = 0
    assert dimension["TRANSAKT"]["category"]["index"]["B1GQK"] == 0
    add_json("data", payload)
    add_json("tableinfo", "tableinfo_nan1")
    add_body("data", b"".join(kept))
    plain = client.data("NAN1", NAN1, wide=True)
    bulk = client.data("NAN1", NAN1, bulk=True, wide=True)
    pd.testing.assert_frame_equal(bulk, plain)
    assert bulk["B1GQK.LAN_C"].tolist() == [0]
    assert bulk["B1GQK.L_V"].isna().all()


@responses.activate
def test_bulk_wide_over_the_cell_limit(client, caplog, monkeypatch):
    """This function checks that a table over the limit is built from the series of the answer, with a warning."""
    monkeypatch.setattr("dst.client.CELL_LIMIT", 71)  # 18 rows of 4 cells are 72
    serve_table(MIXED)
    frame = client.data("MADEUP", EVERYTHING, bulk=True, wide=True)
    assert frame.columns.tolist() == ["date", "period", "000.E", "000.F", "101.F"]
    assert frame["period"].tolist() == ["2024K1", "2024K2"]
    assert frame["000.E"].tolist() == [5, 0]
    assert frame["000.F"].fillna(-1).tolist() == [-1, 7]
    assert "3 of the 6 series and 2 of the 3 periods" in caplog.text


@responses.activate
@pytest.mark.parametrize("value", ["..", "0.5", None])
def test_bulk_wide_uses_the_tables_value(client, value):
    """This function checks that the cells left out get the value the table names, 0 when it names none."""
    serve_table(MIXED, left_out=value)
    frame = client.data("MADEUP", EVERYTHING, bulk=True, wide=True)
    expected = {"..": -1, "0.5": 0.5, None: 0}[value]
    assert frame["101.E"].fillna(-1).tolist() == [expected] * 3


def test_selection_parsing():
    """This function checks that strings split on top-level commas; lists and ints pass through."""
    assert _selection({"A": "1, 2", "B": ["x", " y "], "C": 2024}) == [
        ("A", ["1", "2"]),
        ("B", ["x", "y"]),
        ("C", ["2024"]),
    ]
    assert _selection(None) == []
    with pytest.raises(ValueError, match="empty selection"):
        _selection({"A": " "})


def test_a_variable_selected_twice():
    """This function checks that two spellings of one variable are refused, before a request."""
    for twice in ({"Tid": "2024K1", "TID": "2024K2"}, {"Tid": "1", "Tid ": "2"}):
        with pytest.raises(ValueError, match="names a variable twice: 'T"):
            _selection(twice)


def test_split_values_keeps_bracketed_commas():
    """This function checks that a comma inside a sum or an nth rule does not split it."""
    assert split_values("sum(0-4,5-9),10,[x,y],(-n+3)") == [
        "sum(0-4,5-9)",
        "10",
        "[x,y]",
        "(-n+3)",
    ]


# -- raw formats and downloads ------------------------------------------------------


@responses.activate
def test_data_raw_csv(client):
    """This function checks that ``data_raw`` returns the text without its byte-order mark."""
    add_body("data", raw("csv_folk1a.csv"))
    text = client.data_raw("folk1a", FOLK1A, fmt="csv", time_order="Ascending")

    assert text.startswith("OMRÅDE;KØN;TID;INDHOLD")
    body = sent()
    assert body["format"] == "CSV"
    assert body["timeOrder"] == "Ascending"
    assert "valuePresentation" not in body


def test_data_raw_refuses_binary_and_unknown(client):
    """This function checks that binary formats go through download; unknown formats are refused."""
    with pytest.raises(ValueError, match="download"):
        client.data_raw("FOLK1A", fmt="xlsx")
    with pytest.raises(ValueError, match="fmt must be one of"):
        client.data_raw("FOLK1A", fmt="parquet")


@responses.activate
def test_download_streams_to_file(client, tmp_path):
    """This function checks that ``download`` writes the answer's bytes as served."""
    add_body("data", raw("bulk_nan1.csv"))
    path = client.download(
        tmp_path / "nan1.csv", "NAN1", NAN1, value_presentation="Code"
    )

    assert path.read_bytes() == raw("bulk_nan1.csv")
    assert sent()["format"] == "BULK"
    assert sent()["valuePresentation"] == "Code"


@responses.activate
def test_download_binary(client, tmp_path):
    """This function checks that a binary format (XLSX) is written untouched."""
    add_body(
        "data",
        b"PK\x03\x04binary",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    path = client.download(tmp_path / "f.xlsx", "FOLK1A", FOLK1A, fmt="XLSX")
    assert path.read_bytes() == b"PK\x03\x04binary"


@pytest.fixture
def folder(tmp_path):
    """This function returns an empty folder (``tmp_path`` holds the stand-in home)."""
    empty = tmp_path / "downloads"
    empty.mkdir()
    return empty


# What a cut answer raises: the second with urllib3 before version 2.
CUT = (requests.RequestException, ValueError)


def serve_cut_answer() -> None:
    """This function serves a data answer whose body stops before its announced end."""
    responses.add(
        responses.POST,
        f"{BASE}/data",
        body=raw("bulk_nan1.csv")[:500],
        headers={"Content-Length": "4129"},
        content_type="text/csv; charset=utf-8",
    )


@responses.activate
def test_download_that_breaks_off_keeps_the_earlier_file(client, folder):
    """This function checks that a cut answer raises, and leaves the earlier file and nothing else."""
    target = folder / "nan1.csv"
    target.write_bytes(b"earlier")
    serve_cut_answer()
    with pytest.raises(CUT):
        client.download(target, "NAN1", NAN1)
    assert target.read_bytes() == b"earlier"
    assert list(folder.iterdir()) == [target]


@responses.activate
def test_download_that_breaks_off_leaves_no_file(client, folder):
    """This function checks that a cut answer writes no file when there was none."""
    serve_cut_answer()
    with pytest.raises(CUT):
        client.download(folder / "nan1.csv", "NAN1", NAN1)
    assert list(folder.iterdir()) == []


@responses.activate
def test_download_replaces_the_earlier_file(client, folder):
    """This function checks that a complete answer takes the place of a longer earlier file."""
    target = folder / "nan1.csv"
    target.write_bytes(b"earlier" * 1000)
    add_body("data", raw("bulk_nan1.csv"))
    assert client.download(target, "NAN1", NAN1) == target
    assert target.read_bytes() == raw("bulk_nan1.csv")
    assert list(folder.iterdir()) == [target]


@responses.activate
def test_download_refuses_a_short_answer(client, folder, monkeypatch):
    """This function checks that an empty answer, or a cut one that raises nothing, does not replace a file."""
    target = folder / "nan1.csv"
    target.write_bytes(b"earlier")
    add_body("data", b"")
    with pytest.raises(ValueError, match="0 bytes instead of at least 1;"):
        client.download(target, "NAN1", NAN1)
    # urllib3 before version 2 ends a cut body without an error.
    serve_cut_answer()
    monkeypatch.setattr(
        requests.Response, "iter_content", lambda self, chunk_size: iter([b"cut"])
    )
    with pytest.raises(ValueError, match="3 bytes instead of at least 4129;"):
        client.download(target, "NAN1", NAN1)
    assert target.read_bytes() == b"earlier"


def access_rights(path: Path) -> list[str]:
    """This function lists who may do what with a file on Windows, as ``icacls`` shows it."""
    icacls = Path(os.environ["SYSTEMROOT"], "System32", "icacls.exe")
    # Run in the file's folder, so that the output starts with the bare name.
    shown = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - a fixed system program
        [icacls, path.name], cwd=path.parent, capture_output=True, check=True
    )
    listed = shown.stdout.decode(errors="replace").removeprefix(path.name)
    return [line.strip() for line in listed.splitlines() if ":(" in line]


@pytest.mark.skipif(os.name != "nt", reason="Windows access rights")
@responses.activate
def test_download_has_the_rights_of_its_folder(client, folder):
    """This function checks that whoever may read the folder may read a downloaded file, new or replaced."""
    icacls = Path(os.environ["SYSTEMROOT"], "System32", "icacls.exe")
    # pytest's folders are private: let the group Users (S-1-5-32-545) read this one.
    subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - a fixed system program
        [icacls, folder, "/grant", "*S-1-5-32-545:(OI)(CI)R"],
        capture_output=True,
        check=True,
    )
    direct = folder / "direct.csv"
    direct.write_bytes(b"x")
    add_body("data", raw("bulk_nan1.csv"))
    for _ in range(2):
        path = client.download(folder / "nan1.csv", "NAN1", NAN1)
        assert access_rights(path) == access_rights(direct)
    assert len(access_rights(direct)) > 1


@responses.activate
def test_download_where_no_file_may_be_added(client, folder, monkeypatch):
    """This function checks that a folder that refuses new entries is an error at once, before the request."""
    target = folder / "nan1.csv"
    target.write_bytes(b"earlier")
    tried = []

    def refuse(path: object, *_: object, **__: object) -> None:
        """This function refuses a new folder, as Windows does without the right to add one."""
        tried.append(path)
        if len(tried) > 1:
            pytest.fail("a second folder was tried")
        raise PermissionError(errno.EACCES, "Access is denied", str(path))

    monkeypatch.setattr("os.mkdir", refuse)
    with pytest.raises(PermissionError, match="Access is denied") as info:
        client.download(target, "NAN1", NAN1)
    # The error names the user's folder, not the one that was refused in it.
    assert info.value.filename == str(folder)
    assert len(tried) == 1
    assert target.read_bytes() == b"earlier"
    assert list(folder.iterdir()) == [target]
    assert len(responses.calls) == 0


@responses.activate
def test_download_through_a_link(client, folder, tmp_path):
    """This function checks that a link stays a link, and its file gets the new content."""
    held = tmp_path / "held.csv"
    held.write_bytes(b"earlier")
    link = folder / "nan1.csv"
    try:
        link.symlink_to(held)
    except OSError:
        pytest.skip("this system does not let the user make links")
    add_body("data", raw("bulk_nan1.csv"))
    assert client.download(link, "NAN1", NAN1) == link
    assert link.is_symlink()
    assert held.read_bytes() == raw("bulk_nan1.csv")
    assert list(folder.iterdir()) == [link]


@responses.activate
def test_download_to_a_device(client):
    """This function checks that a device is written to, not replaced by a file."""
    add_body("data", raw("bulk_nan1.csv"))
    assert client.download(os.devnull, "NAN1", NAN1) == Path(os.devnull)
    assert not Path(os.devnull).is_file()


@responses.activate
def test_download_of_a_compressed_answer(client, folder):
    """This function checks that the length of a compressed body is not compared with the text's."""
    packed = gzip.compress(b"x" * 10, mtime=0)  # longer than the ten bytes
    responses.add(
        responses.POST,
        f"{BASE}/data",
        body=packed,
        headers={"Content-Encoding": "gzip", "Content-Length": str(len(packed))},
    )
    path = client.download(folder / "x.txt", "NAN1", NAN1)
    assert path.read_bytes() == b"x" * 10


@responses.activate
def test_download_checks_the_destination_first(client, tmp_path):
    """This function checks that a file that cannot be written is an error before the request."""
    protected = tmp_path / "nan1.csv"
    protected.write_bytes(b"earlier")
    protected.chmod(0o444)
    # A folder is a PermissionError on Windows, an IsADirectoryError elsewhere.
    refusals = (PermissionError, IsADirectoryError, FileNotFoundError)
    for target in (tmp_path, protected, tmp_path / "missing" / "nan1.csv"):
        with pytest.raises(refusals):
            client.download(target, "NAN1", NAN1)
    protected.chmod(0o644)
    assert protected.read_bytes() == b"earlier"
    assert len(responses.calls) == 0


# -- files ---------------------------------------------------------------------------


@responses.activate
def test_to_files(client, tmp_path):
    """This function checks that CSV, Excel and Parquet writers return the rows or the path."""
    for _ in range(3):
        add_json("data", "data_folk1a")
    assert client.to_csv(tmp_path / "f.csv", "FOLK1A", FOLK1A) == 4
    assert client.to_excel(tmp_path / "f.xlsx", "FOLK1A", FOLK1A, wide=True) == 1
    path = client.to_parquet(tmp_path / "f.parquet", "FOLK1A", FOLK1A)
    assert pd.read_parquet(path)["OMRÅDE_label"].tolist()[0] == "All Denmark"
    assert pd.read_csv(tmp_path / "f.csv", dtype=str)["OMRÅDE"].tolist()[0] == "000"


# -- errors --------------------------------------------------------------------------


@responses.activate
def test_unknown_table(client):
    """This function checks that ``EXTRACT-NOTFOUND`` is a NotFoundError with the API's message."""
    add_json("tableinfo", "error_table", status=400)
    with pytest.raises(NotFoundError, match="Table does not exist: NOPE99") as info:
        client.tableinfo("NOPE99")
    assert info.value.status_code == 400
    assert info.value.error_code == "EXTRACT-NOTFOUND"
    assert info.value.url == f"{BASE}/tableinfo"


@responses.activate
def test_unknown_value(client):
    """This function checks that the error for an unknown value names it."""
    add_json("data", "error_value", status=400)
    with pytest.raises(NotFoundError, match="Can't find value: 999"):
        client.data("FOLK1A", {"OMRÅDE": "999", "Tid": "2024K1"})


@responses.activate
def test_over_the_cell_limit(client):
    """This function checks that ``REQUEST-LIMIT`` is a CellLimitError suggesting BULK."""
    add_json("data", "error_limit", status=400)
    with pytest.raises(CellLimitError, match="Use BULK"):
        client.data("FOLK1A", {"OMRÅDE": "*", "Tid": "*"})


@responses.activate
def test_required_variable(client):
    """This function checks that another refusal is a DSTHTTPError carrying its code."""
    add_json("data", "error_elimination", status=400)
    with pytest.raises(
        DSTHTTPError, match="Values must be selected for variable: ENHED"
    ) as info:
        client.data("PRIS111", {"Tid": "2024M01"})
    assert info.value.error_code == "EXTRACT-NOTALLOWED"
    assert not isinstance(info.value, NotFoundError)


@responses.activate
def test_error_that_is_not_json(client):
    """This function checks that a plain-text error keeps a short slice of the body."""
    add_body("tables", b"Service   Unavailable", content_type="text/plain", status=503)
    for _ in range(4):
        add_body(
            "tables", b"Service   Unavailable", content_type="text/plain", status=503
        )
    with pytest.raises(DSTHTTPError, match=r"\[503\]: Service Unavailable") as info:
        client.tables()
    assert not info.value.error_code


@responses.activate
def test_html_page_is_a_block(client):
    """This function checks that an HTML page instead of data is a BlockedError; no workaround."""
    add_body("subjects", b"<html>captcha</html>", content_type="text/html")
    with pytest.raises(BlockedError, match="HTML page"):
        client.subjects()


@responses.activate
def test_html_error_page_is_a_block(client):
    """This function checks that an HTML error page is a BlockedError too."""
    add_body(
        "subjects", b"<html>forbidden</html>", content_type="text/html", status=403
    )
    with pytest.raises(BlockedError):
        client.subjects()


@responses.activate
def test_html_format_is_allowed(client):
    """This function checks that asking for the HTML format gets HTML text."""
    add_body("data", b"<table></table>", content_type="text/html; charset=utf-8")
    assert client.data_raw("FOLK1A", FOLK1A, fmt="HTML") == "<table></table>"


@responses.activate
def test_not_json(client):
    """This function checks that a success answer that is not JSON is a ValueError."""
    add_body("subjects", b"nope", content_type="text/json")
    with pytest.raises(ValueError, match="not JSON"):
        client.subjects()


@responses.activate
def test_retries_then_succeeds(client, sleeps):
    """This function checks that a 503 is retried after a pause."""
    add_body("subjects", b"busy", content_type="text/plain", status=503)
    add_json("subjects", "subjects")
    assert client.subjects()[0].id == "1"
    assert len(responses.calls) == 2
    assert sleeps


@responses.activate
def test_retry_is_logged_as_a_post(client, caplog):
    """This function checks that the retry warning names the POST and the function."""
    add_body("subjects", b"busy", content_type="text/plain", status=503)
    add_json("subjects", "subjects")
    with caplog.at_level("WARNING", logger="dst"):
        client.subjects()
    assert "Retrying POST subjects in 1.0s (attempt 2/" in caplog.text


@responses.activate
def test_download_error(client, tmp_path):
    """This function checks that a refused download raises before a file is written."""
    add_json("data", "error_table", status=400)
    with pytest.raises(NotFoundError, match="Table does not exist"):
        client.download(tmp_path / "x.csv", "NOPE99", NAN1)
    assert not (tmp_path / "x.csv").exists()


@responses.activate
def test_requests_are_throttled(client, sleeps):
    """This function checks that back-to-back requests wait about a second apart."""
    add_json("subjects", "subjects")
    add_json("subjects", "subjects")
    client.subjects()
    client.subjects()
    assert sleeps
    assert 0.9 < max(sleeps) <= 1.0


# -- cache ----------------------------------------------------------------------------


@responses.activate
def test_cache_is_off_by_default(client):
    """This function checks that without a cache every call asks the API."""
    add_json("subjects", "subjects")
    add_json("subjects", "subjects")
    client.subjects()
    client.subjects()
    assert len(responses.calls) == 2


@responses.activate
def test_cache_opt_in(tmp_path):
    """This function checks that with a folder, a repeated call is served from disk, per language."""
    add_json("subjects", "subjects")
    add_json("subjects", "subjects")
    english = DSTClient(cache_dir=tmp_path)
    english.subjects()
    english.subjects()
    assert len(responses.calls) == 1
    DSTClient(cache_dir=tmp_path, lang="da").subjects()
    assert len(responses.calls) == 2
    stored = list(tmp_path.rglob("*.json"))
    assert stored
    entry = json.loads(stored[0].read_text("utf-8"))
    assert base64.b64decode(entry["content"]).decode("utf-8").startswith("[")


@responses.activate
def test_download_is_never_cached(tmp_path):
    """This function checks that ``download`` asks the API each time, even with a cache."""
    add_body("data", raw("bulk_nan1.csv"))
    add_body("data", raw("bulk_nan1.csv"))
    client = DSTClient(cache_dir=tmp_path / "cache")
    client.download(tmp_path / "a.csv", "NAN1", NAN1)
    client.download(tmp_path / "b.csv", "NAN1", NAN1)
    assert len(responses.calls) == 2
    assert not list((tmp_path / "cache").rglob("*.json"))
