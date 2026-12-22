"""Lets the tool run as `python -m ficon`."""

import sys

from ficon.cli import main

if __name__ == "__main__":
    sys.exit(main())
