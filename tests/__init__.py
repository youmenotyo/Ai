"""Offline test package for Mini UACIS.

These tests never contact Discord or Gemini and do not need credentials.
Run from the project root:  python -m unittest
"""

import os
import sys

# Make the project root importable regardless of the current directory.
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
