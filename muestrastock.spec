# -*- mode: python ; coding: utf-8 -*-
# Compilar: .venv\\Scripts\\pyinstaller muestrastock.spec --noconfirm
# Modo carpeta (onedir): arranca más rápido que un único .exe, que se descomprime cada vez.

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[("src/db/schema.sql", "src/db")],
    excludes=["pytest", "ruff", "tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="MuestraStock",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="MuestraStock", upx=False)
