"""Start the packaged server without writing into the plugin installation."""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pixelwright.server import main

if __name__ == "__main__":
    main()
