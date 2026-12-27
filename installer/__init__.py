"""FastballX's setup: everything the launcher (launcher/, FastballX.exe) does besides drawing itself.

The launcher starts `python -m installer <command>` with the Python in engine/python and reads one JSON object per
line from it (events.py). cli.py lists the commands. Standard library only.
"""
