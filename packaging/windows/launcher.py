"""Ponto de entrada do executável gerado pelo PyInstaller."""
import sys

if "--lhm-worker" in sys.argv[1:]:
    # processo dos sensores (LibreHardwareMonitor): sem Qt, fala com o Syntra por texto
    from syntra_studio.fans_worker import main
else:
    from syntra_studio.gui.app import main

sys.exit(main())
