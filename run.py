#!/usr/bin/env python3
"""Run the NAV strike + reconciliations and write sample reports."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "src"))
from fund_nav.engine import main

if __name__ == "__main__":
    main()
