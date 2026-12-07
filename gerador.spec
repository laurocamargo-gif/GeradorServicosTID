# -*- mode: python ; coding: utf-8 -*-
# Gera dist/GeradorServicosTID/GeradorServicosTID.exe  (pyinstaller gerador.spec)
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas = [("assets", "assets")]
binaries = []
hidden = []
for pkg in ("faster_whisper", "ctranslate2"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h
from PyInstaller.utils.hooks import collect_submodules
hidden += collect_submodules("send2trash")    # envio para a Lixeira do Windows
hidden += collect_submodules("anthropic.lib")   # clientes Foundry/Bedrock carregados sob demanda
hidden += collect_submodules("yt_dlp")
for pkg in ("pypdfium2", "pypdfium2_raw"):   # PDF escaneado: biblioteca nativa do PDFium
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h        # download de vídeos por link (extratores carregados sob demanda)
datas += collect_data_files("docx")          # modelo padrão do Word usado pelo python-docx
datas += collect_data_files("onnxruntime")

# ffmpeg/ffprobe embutidos (copiados para bin/ pelo workflow de build)
import os
for exe in ("ffmpeg.exe", "ffprobe.exe"):
    if os.path.exists(os.path.join("bin", exe)):
        binaries.append((os.path.join("bin", exe), "bin"))

a = Analysis(
    ["main.py"],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    # python-docx abre templates via "docx/parts/../templates": a pasta docx/parts precisa existir
    module_collection_mode={"docx": "py"},
    excludes=["tkinter", "matplotlib", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="GeradorServicosTID",
    icon="assets/icone_tid.ico",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="GeradorServicosTID", upx=False)
