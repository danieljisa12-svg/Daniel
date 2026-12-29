"""Punto de entrada del programa instalado (PyInstaller)."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from hj_archivo.gui import main

    sys.exit(main())
