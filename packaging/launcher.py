"""Ponto de entrada usado pelo PyInstaller (o app empacotado)."""

import sys

from openpedalboard.app import main

if __name__ == "__main__":
    sys.exit(main())
