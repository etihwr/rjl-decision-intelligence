"""Entry point that works under python -I (isolated mode does not add the script's folder to the import path)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rjl_di.__main__ import main  # noqa: E402

sys.exit(main())
