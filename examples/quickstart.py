"""This module is a runnable tour of dst-client (calls the live StatBank API, 4 requests)."""

from __future__ import annotations  # For postponed evaluation of annotations

from dst import DSTClient  # For the client the tour uses


def main() -> None:
    """This function finds a table, reads its variables and fetches a few cells."""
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
