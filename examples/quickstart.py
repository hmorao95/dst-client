"""A runnable tour of dst-client (calls the live StatBank API, 4 requests)."""

from __future__ import annotations

from dst import DSTClient


def main() -> None:
    """Find a table, read its variables and fetch a few cells."""
    with DSTClient(lang="en") as client:
        print(client.tables(search="population quarter").head())
        print(client.variables("FOLK1A"))
        frame = client.data(
            "FOLK1A", {"OMRÅDE": "000,101", "KØN": "1,2", "Tid": "(-n+2)"}
        )
        print(frame)
        print(
            client.data(
                "PRIS111",
                {"VAREGR": "000000", "ENHED": "100", "Tid": "(-n+6)"},
                wide=True,
            )
        )


if __name__ == "__main__":
    main()
