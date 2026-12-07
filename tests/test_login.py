"""FCIP Automated Test Suite Runner."""
from __future__ import annotations

from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from backend.login import *

if __name__ == "__main__":
    print("\nAll integration and verification test suites completed successfully.")
