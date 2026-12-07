"""Serviço com várias fontes (vídeos, links, chamados e documentos juntos).

Cada fonte é processada como num serviço de fonte única, na sua própria pasta
(fontes/f1, fontes/f2…). As telas e imagens vão para as pastas comuns do serviço com o
prefixo da fonte (f1_tela_00120.png, f2_imagem_01.png), para a IA e o documento Word.
O andamento de cada fonte fica em fonte["feito"], então pausar e continuar funciona no meio.
"""
import shutil
from pathlib import Path

from PIL import Image

from . import chamado, download, fonte_documento, transcricao, video

ROTULOS = {"video": "Vídeo", "link": "Link de vídeo", "chamado": "Chamado", "documento": "Documento"}
DEFINICAO = ("chamado", "documento")      # fontes que definem o serviço (têm prioridade)


def rotulo(f: dict) -> str:
    return f"Fonte {f['id'][1:]} – {ROTULOS[f['tipo']]} ({f['nome']})"


def _pasta(p, f) -> Path:
    d = p.pasta / "fontes" / f["id"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _feito(p, f, etapa: str):
    f.setdefault("feito", [])
    if etapa not in f["feito"]:
        f["feito"].append(etapa)
    p.salvar()


def _ordem(p, f) -> str:
    return f"Fonte {f['id'][1:]} de {len(p.fontes)} ({ROTULOS[f['tipo']].lower()})"


# ------------------------------------------------------------------ etapas
def importar(pipe):
    """Só os links precisam de trabalho aqui: os arquivos foram copiados ao criar o serviço."""
    p = pipe.p
    for f in p.fontes:
        pipe._checar()
        if "importado" in f.get("feito", []):
            continue
        pipe.aviso(f"{_ordem(p, f)}: baixando o vídeo do link…", None)
        arq = download.baixar(f["url"], _pasta(p, f), pipe.cfg.ffmpeg(),
                              progresso=lambda fr, txt, f=f: pipe.aviso(f"{_ordem(p, f)}: baixando… {txt}", fr),
                              cancelado=lambda: pipe._cancelado)
        f["arquivo"] = str(arq.relative_to(p.pasta))
        _feito(p, f, "importado")
    p.concluir("importado")


def ler(pipe):
    """Transcreve vídeos e lê chamados e documentos."""
    p, cfg = pipe.p, pipe.cfg
    for f in p.fontes:
        pipe._checar()
        if "lido" in f.get("feito", []):
            continue
        d, arq = _pasta(p, f), p.pasta / f["arquivo"]
        if f["tipo"] in ("video", "link"):
            pipe.aviso(f"{_ordem(p, f)}: extraindo o áudio…", None)
            audio = video.extrair_audio(cfg.ffmpeg(), arq, d / "audio.pcm")
            pipe._checar()
            segs = transcricao.transcrever(audio, cfg.modelo_whisper, cfg.pasta_modelos_whisper,
                                           lambda fr, f=f: pipe.aviso(f"{_ordem(p, f)}: transcrevendo o áudio…", fr))
            audio.unlink(missing_ok=True)
            if not segs:
                raise RuntimeError(f"{rotulo(f)}: nenhuma fala foi reconhecida. Verifique se o vídeo tem áudio.")
            p.gravar_json(f"fontes/{f['id']}/transcricao.json", segs)
        elif f["tipo"] == "chamado":
            pipe.aviso(f"{_ordem(p, f)}: lendo o histórico do chamado…", None)
            p.gravar_json(f"fontes/{f['id']}/chamado.json", chamado.extrair(arq, None))
        else:
            pipe.aviso(f"{_ordem(p, f)}: lendo o documento…", None)
            p.gravar_json(f"fontes/{f['id']}/documento.json", fonte_documento.extrair(arq, None))
        _feito(p, f, "lido")
    p.gravar_json("multiplo.json", {"campos": campos_abertura(p)})
    p.concluir("transcrito")


def _copiar_com_prefixo(p, f, lista: list[dict], evento) -> list[dict]:
    d = _pasta(p, f)
    saida = []
    for t in lista:
        novo = f"{f['id']}_{t['arquivo']}"
        shutil.copy2(d / "telas" / t["arquivo"], p.sub("telas") / novo)
        grade = d / "telas_grade" / t["arquivo"]
        if not grade.exists():
            with Image.open(d / "telas" / t["arquivo"]) as pil:
                video.grade(pil).save(grade)
        shutil.copy2(grade, p.sub("telas_grade") / novo)
        saida.append({**t, "arquivo": novo, "fonte": f["id"], "evento": evento(t), "tempo": t.get("tempo")})
    return saida


def extrair(pipe):
    """Telas dos vídeos e imagens dos chamados e documentos."""
    p, ff = pipe.p, pipe.cfg.ffmpeg()
    for f in p.fontes:
        pipe._checar()
        if "imagens" in f.get("feito", []):
            continue
        d, arq = _pasta(p, f), p.pasta / f["arquivo"]
        (d / "telas").mkdir(exist_ok=True); (d / "telas_grade").mkdir(exist_ok=True)
        if f["tipo"] in ("video", "link"):
            pipe.aviso(f"{_ordem(p, f)}: identificando as mudanças de tela…", None)
            momentos = video.selecionar_momentos(ff, arq)
            telas = video.extrair_telas(ff, arq, d / "telas", d / "telas_grade", momentos)
            f["duracao"] = video.duracao(ff, arq)
            f["telas"] = _copiar_com_prefixo(
                p, f, telas, lambda t, f=f: f"{rotulo(f)}, {int(t['tempo'] // 60)}:{int(t['tempo'] % 60):02d}")
        else:
            pipe.aviso(f"{_ordem(p, f)}: separando as imagens…", None)
            mod = chamado if f["tipo"] == "chamado" else fonte_documento
            dados = mod.extrair(arq, d / "telas")
            f["telas"] = _copiar_com_prefixo(p, f, [{**i, "tempo": None} for i in dados["imagens"]],
                                             lambda t, f=f: f"{rotulo(f)} – {t.get('evento', '')}")
        _feito(p, f, "imagens")
    info = {"tipo": "multiplo",
            "fontes": [{"id": f["id"], "tipo": f["tipo"], "nome": f["nome"]} for f in p.fontes],
            "telas": [t for f in p.fontes for t in f.get("telas", [])]}
    p.gravar_json("video.json", info)
    p.concluir("telas")


# ------------------------------------------------------------------ dados para a IA
def campos_abertura(p) -> dict:
    """Rascunho de abertura escrito nas fontes que definem o serviço (chamado antes de documento)."""
    campos: dict = {}
    for tipo in DEFINICAO:
        for f in p.fontes:
            if f["tipo"] != tipo:
                continue
            dados = p.ler_json(f"fontes/{f['id']}/{tipo}.json") or {}
            for k, v in (dados.get("campos") or {}).items():
                campos.setdefault(k, v)
    return campos


def secoes(p) -> list[dict]:
    """Texto de cada fonte para o prompt, com as imagens já com o prefixo da fonte."""
    out = []
    for f in p.fontes:
        if f["tipo"] in ("video", "link"):
            segs = p.ler_json(f"fontes/{f['id']}/transcricao.json") or []
            texto = "Transcrição do áudio (com tempos):\n" + transcricao.como_texto(segs)
        else:
            mod = chamado if f["tipo"] == "chamado" else fonte_documento
            dados = p.ler_json(f"fontes/{f['id']}/{f['tipo']}.json") or {}
            texto = mod.como_texto(dados).replace("telas_grade/", f"telas_grade/{f['id']}_")
        out.append({"id": f["id"], "tipo": f["tipo"], "rotulo": rotulo(f), "texto": texto,
                    "define": f["tipo"] in DEFINICAO})
    return out


def descricao_origem(p) -> str:
    return "; ".join(f"{ROTULOS[f['tipo']]} {f['nome']}" for f in p.fontes)
