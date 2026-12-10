"""Gera a especificação em Word (.docx) com a identidade visual da TID Software."""
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageDraw

from . import marca

_RGB = lambda h: RGBColor.from_string(h)


# ---------------------------------------------------------------- figuras
def localizar_tela(pasta_telas: Path, nome: str | None) -> Path | None:
    """Acha a imagem citada pela IA mesmo que ela venha com caminho ("telas_grade/tela_00120.png"),
    rótulo ("Imagem: …"), outra caixa de letras ou sem extensão."""
    if not nome:
        return None
    base = str(nome).replace("\\", "/").split("/")[-1].strip().strip('"\'')
    base = base.split(":")[-1].strip()
    candidatos = [base, base + ".png"] if not base.lower().endswith(".png") else [base]
    for c in candidatos:
        if (pasta_telas / c).exists():
            return pasta_telas / c
    existentes = {p.name.lower(): p for p in pasta_telas.glob("*.png")} if pasta_telas.exists() else {}
    for c in candidatos:
        if c.lower() in existentes:
            return existentes[c.lower()]
    return None


def montar_figura(tela: Path, figura: dict, destino: Path) -> Path:
    """Recorta a tela e contorna as regiões de destaque em vermelho TID."""
    im = Image.open(tela).convert("RGB")
    w, h = im.size
    cor = tuple(int(marca.VERMELHO[i:i + 2], 16) for i in (0, 2, 4))

    def limitar(r):
        x1, y1, x2, y2 = r
        x1, x2 = sorted((max(0, min(w, x1)), max(0, min(w, x2))))
        y1, y2 = sorted((max(0, min(h, y1)), max(0, min(h, y2))))
        return x1, y1, x2, y2

    d = ImageDraw.Draw(im)
    esp = max(3, w // 400)
    for r in figura.get("destaques") or []:
        x1, y1, x2, y2 = limitar(r)
        if x2 - x1 > 4 and y2 - y1 > 4:
            d.rectangle((x1 - esp, y1 - esp, x2 + esp, y2 + esp), outline=cor, width=esp)
    rec = figura.get("recorte")
    if rec:
        x1, y1, x2, y2 = limitar(rec)
        if x2 - x1 > 50 and y2 - y1 > 50:
            m = 8
            im = im.crop((max(0, x1 - m), max(0, y1 - m), min(w, x2 + m), min(h, y2 + m)))
    im.save(destino)
    return destino


# ---------------------------------------------------------------- utilitários docx
def _sombra(cell, cor: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), cor)
    tcPr.append(shd)


def _bordas(tabela, cor: str = marca.CINZA, esquerda_cor: str | None = None, esquerda_esp: int = 0):
    tblPr = tabela._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{lado}")
        if lado == "left" and esquerda_cor:
            e.set(qn("w:val"), "single"); e.set(qn("w:sz"), str(esquerda_esp)); e.set(qn("w:color"), esquerda_cor)
        else:
            e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:color"), cor)
        e.set(qn("w:space"), "0")
        b.append(e)
    tblPr.append(b)


def _campo(paragrafo, instrucao: str):
    r = paragrafo.add_run()
    for tipo, texto in (("begin", None), (None, instrucao), ("end", None)):
        if tipo:
            fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), tipo); r._r.append(fc)
        else:
            it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = texto; r._r.append(it)
    return r


def _simples(paragrafo):
    """Espaçamento simples e alinhado à esquerda (tabelas, cabeçalho, figuras)."""
    paragrafo.paragraph_format.line_spacing = 1.0
    if paragrafo.alignment is None:
        paragrafo.alignment = WD_ALIGN_PARAGRAPH.LEFT


class _Doc:
    def __init__(self):
        self.d = Document()
        st = self.d.styles["Normal"]
        st.font.name = marca.FONTE
        st.element.rPr.rFonts.set(qn("w:eastAsia"), marca.FONTE)
        st.font.size = Pt(10)
        st.font.color.rgb = _RGB(marca.TEXTO)
        st.paragraph_format.space_after = Pt(4)
        st.paragraph_format.line_spacing = 1.5                 # espaçamento 1,5
        st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for nivel, tam in ((1, 14), (2, 11.5)):
            h = self.d.styles[f"Heading {nivel}"]
            h.font.name = marca.FONTE
            h.element.rPr.rFonts.set(qn("w:ascii"), marca.FONTE)
            h.element.rPr.rFonts.set(qn("w:hAnsi"), marca.FONTE)
            h.font.size = Pt(tam)
            h.font.bold = True
            h.font.color.rgb = _RGB(marca.VERMELHO)
            h.paragraph_format.space_before = Pt(14 if nivel == 1 else 8)
            h.paragraph_format.space_after = Pt(6)
            h.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            h.paragraph_format.line_spacing = 1.15
        s = self.d.sections[0]
        s.left_margin = s.right_margin = Cm(1.27)            # margens estreitas
        s.top_margin = s.bottom_margin = Cm(1.27)
        s.header_distance = s.footer_distance = Cm(0.6)
        self.largura = 18.4

    def cabecalho_rodape(self, titulo: str):
        s = self.d.sections[0]
        cab = s.header
        t = cab.add_table(rows=1, cols=2, width=Cm(self.largura))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        c1, c2 = t.rows[0].cells
        c1.width, c2.width = Cm(6), Cm(self.largura - 6)
        logo = marca.logo()
        if logo.exists():
            c1.paragraphs[0].add_run().add_picture(str(logo), width=Cm(4.2))
        p = c2.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = p.add_run("ESPECIFICAÇÃO DE SERVIÇO\n")
        r.bold = True; r.font.size = Pt(8); r.font.color.rgb = _RGB(marca.CINZA)
        r = p.add_run(titulo)
        r.font.size = Pt(8); r.font.color.rgb = _RGB(marca.VERMELHO)
        # linha vermelha sob o cabeçalho
        linha = cab.add_paragraph()
        pPr = linha._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr"); bt = OxmlElement("w:bottom")
        for k, v in (("val", "single"), ("sz", "12"), ("space", "1"), ("color", marca.VERMELHO)):
            bt.set(qn(f"w:{k}"), v)
        bdr.append(bt); pPr.append(bdr)
        if cab.paragraphs and not cab.paragraphs[0].text and len(cab.paragraphs) > 1:
            cab.paragraphs[0]._p.getparent().remove(cab.paragraphs[0]._p)
        for par in cab.paragraphs + c1.paragraphs + c2.paragraphs:
            _simples(par)

        rod = s.footer.paragraphs[0]
        _simples(rod)
        rod.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = rod.add_run("TID Software — Sistemas Específicos   |   Página ")
        r.font.size = Pt(8); r.font.color.rgb = _RGB(marca.CINZA)
        for instr, sep in (("PAGE", " de "), ("NUMPAGES", "")):
            f = _campo(rod, instr); f.font.size = Pt(8); f.font.color.rgb = _RGB(marca.CINZA)
            if sep:
                r = rod.add_run(sep); r.font.size = Pt(8); r.font.color.rgb = _RGB(marca.CINZA)

    def tabela(self, cab: list[str], linhas: list[list[str]], larguras: list[float]):
        t = self.d.add_table(rows=1, cols=len(cab))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        _bordas(t)
        for i, c in enumerate(cab):
            cell = t.rows[0].cells[i]
            _sombra(cell, marca.VERMELHO)
            _simples(cell.paragraphs[0])
            r = cell.paragraphs[0].add_run(c)
            r.bold = True; r.font.size = Pt(9); r.font.color.rgb = _RGB(marca.BRANCO)
        for n, ln in enumerate(linhas):
            cells = t.add_row().cells
            for i, v in enumerate(ln):
                if n % 2 == 1:
                    _sombra(cells[i], marca.CINZA_FUNDO)
                partes = str(v).split("\n")
                for k, parte in enumerate(partes):
                    p = cells[i].paragraphs[0] if k == 0 else cells[i].add_paragraph()
                    _simples(p)
                    p.paragraph_format.space_after = Pt(1)
                    r = p.add_run(parte); r.font.size = Pt(9)
        fator = self.largura / sum(larguras)
        larguras = [w * fator for w in larguras]
        for i, w in enumerate(larguras):
            t.columns[i].width = Cm(w)
            for row in t.rows:
                row.cells[i].width = Cm(w)
        self.d.add_paragraph()
        return t

    def caixa(self, blocos: list[list[tuple[str, dict]]], mono=False):
        """Caixa cinza com faixa vermelha à esquerda. Cada bloco é um parágrafo de runs."""
        t = self.d.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _bordas(t, cor=marca.CINZA_CLARO, esquerda_cor=marca.VERMELHO, esquerda_esp=24)
        c = t.rows[0].cells[0]
        c.width = Cm(self.largura)
        _sombra(c, marca.CINZA_FUNDO)
        for i, bloco in enumerate(blocos):
            p = c.paragraphs[0] if i == 0 else c.add_paragraph()
            _simples(p)
            p.paragraph_format.space_after = Pt(6 if mono else 1)
            for texto, fmt in bloco:
                r = p.add_run(texto)
                r.font.size = Pt(9.5)
                if mono:
                    r.font.name = "Consolas"
                if fmt.get("negrito"):
                    r.bold = True
                if fmt.get("cor"):
                    r.font.color.rgb = _RGB(fmt["cor"])
        self.d.add_paragraph()

    def figura(self, arq: Path, legenda: str):
        with Image.open(arq) as im:
            w, h = im.size
        largura = min(self.largura - 1, 17.0 * min(1.0, w / 1100))
        if h / w * largura > 15:             # não deixar a figura passar de ~15 cm de altura
            largura = 15 * w / h
        self.d.add_picture(str(arq), width=Cm(largura))
        p = self.d.paragraphs[-1]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _simples(p)                                   # 1,5 aumentaria o espaço em volta da imagem
        p.paragraph_format.keep_with_next = True
        lp = self.d.add_paragraph()
        lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = lp.add_run(legenda)
        r.italic = True; r.font.size = Pt(8.5); r.font.color.rgb = _RGB(marca.CINZA)


# ---------------------------------------------------------------- documento
def texto_abertura(a: dict) -> str:
    return (f"Propósito: {a['proposito']}\n\n"
            f"Solicitante: {a['solicitante']}\n\n"
            f"Caminho: {a['caminho']}\n\n"
            f"Descrição: {a['descricao']}\n\n"
            f"Tem anexo?: {a['tem_anexo']}")


def _mmss(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


# Seções que um modelo de documento pode incluir (a capa com a identificação sai sempre).
SECOES = (("contexto", "Contexto e objetivo"), ("caminho", "Caminho no sistema"),
          ("regras", "Regras de negócio"), ("decisoes", "Decisões registradas"),
          ("criterios", "Critérios de aceite"), ("testes", "Casos de teste"),
          ("pendencias", "Pontos em aberto"))
TODAS = tuple(k for k, _ in SECOES)


def nome_arquivo(titulo: str, modelo: str = "", secoes: list | tuple | None = None) -> str:
    """Documento completo mantém o nome de sempre; os parciais levam o nome do modelo."""
    parcial = secoes is not None and set(secoes) != set(TODAS)
    def limpo(t: str) -> str:
        return "".join(ch for ch in t if ch not in '<>:"/\\|?*')
    base = limpo(f"Especificacao - {titulo}")[:100]
    return base + (limpo(f" - {modelo or 'Personalizado'}")[:40] if parcial else "") + ".docx"


def gerar(an: dict, pasta_telas: Path, pasta_figuras: Path, info_video: dict, destino: Path,
          avisos: list | None = None, secoes: list | tuple | None = None, modelo: str = "") -> Path:
    incluir = set(TODAS if secoes is None else secoes)
    pasta_figuras.mkdir(parents=True, exist_ok=True)
    tempos = {t["arquivo"]: t["tempo"] for t in info_video.get("telas", [])}
    doc = _Doc()
    d = doc.d
    doc.cabecalho_rodape(an["titulo"])

    # ---- capa / identificação
    p = d.add_paragraph()
    r = p.add_run("Especificação de Serviço")
    r.font.size = Pt(22); r.bold = True; r.font.color.rgb = _RGB(marca.VERMELHO)
    p = d.add_paragraph()
    r = p.add_run(an["titulo"])
    r.font.size = Pt(13); r.font.color.rgb = _RGB(marca.TEXTO)
    p.paragraph_format.space_after = Pt(12)
    if incluir != set(TODAS) and modelo:
        p = d.add_paragraph()
        r = p.add_run(f"Documento resumido — modelo {modelo}: "
                      + ", ".join(rot for k, rot in SECOES if k in incluir))
        r.italic = True; r.font.size = Pt(9); r.font.color.rgb = _RGB(marca.CINZA)
    pend = an.get("perguntas") or []
    doc.tabela(["Item", "Informação"], [
        ["Módulo", an["modulo"]],
        ["Rotina", an["rotina"]],
        ["Tipo de solicitação", an["tipo_solicitacao"]],
        ["Solicitante", an["abertura"]["solicitante"]],
        ["Origem", (f"Chamado {info_video.get('numero') or ''} ({info_video.get('nome_arquivo', '')})"
                    if info_video.get("tipo") == "chamado" else
                    f"Documento {info_video.get('nome_arquivo', '')}"
                    if info_video.get("tipo") == "documento" else
                    "Várias fontes: " + "; ".join(
                        f"{ {'video': 'Vídeo', 'link': 'Link de vídeo', 'chamado': 'Chamado', 'documento': 'Documento'}[f['tipo']]} {f['nome']}"
                        for f in info_video.get("fontes", []))
                    if info_video.get("tipo") == "multiplo" else
                    f"Vídeo explicativo ({_mmss(info_video.get('duracao', 0))}) — {info_video.get('nome_video', '')}")],
        ["Data", date.today().strftime("%d/%m/%Y")],
        ["Status", "Rascunho — com pontos em aberto" if pend else "Pronto para revisão"],
    ], [4.5, 12.5])

    n = 0

    def secao(titulo: str):
        nonlocal n
        n += 1
        d.add_heading(f"{n}. {titulo}", 1)

    # ---- contexto
    if "contexto" in incluir:
        secao("Contexto e objetivo")
        d.add_paragraph(an["contexto"])
        doc.tabela(["Situação atual", "Situação desejada"],
                   [[an["situacao_atual"], an["situacao_desejada"]]], [8.5, 8.5])

    # ---- caminho
    if "caminho" in incluir:
        secao("Caminho no sistema")
    nfig = 0
    for i, passo in enumerate(an["passos"] if "caminho" in incluir else [], 1):
        p = d.add_paragraph()
        r = p.add_run(f"Passo {i} — "); r.bold = True; r.font.color.rgb = _RGB(marca.VERMELHO)
        p.add_run(passo["texto"])
        fig = passo.get("figura")
        tela = localizar_tela(pasta_telas, fig.get("tela")) if fig else None
        if fig and tela is None and avisos is not None:
            avisos.append(f"Figura do passo {i} não encontrada: {fig.get('tela')!r}")
        if tela is not None:
            nfig += 1
            arq = montar_figura(tela, fig, pasta_figuras / f"figura_{nfig:02d}.png")
            t = tempos.get(tela.name)
            sufixo = f" (vídeo {_mmss(t)})" if t is not None else ""
            doc.figura(arq, f"Figura {nfig} – {fig['legenda']}{sufixo}")

    # ---- regras
    if "regras" in incluir:
        secao("Regras de negócio")
        doc.tabela(["ID", "Regra"], [[r["id"], r["texto"]] for r in an["regras"]], [2, 15])
    if "regras" in incluir and an.get("mensagem_sugerida"):
        p = d.add_paragraph()
        r = p.add_run("Mensagem sugerida: "); r.bold = True
        r = p.add_run(f"\"{an['mensagem_sugerida']}\""); r.italic = True

    # ---- decisões
    if "decisoes" in incluir and an.get("decisoes"):
        secao("Decisões registradas com o solicitante")
        doc.tabela(["Pergunta", "Decisão"], [[x["pergunta"], x["resposta"]] for x in an["decisoes"]], [8, 9])

    # ---- critérios
    if "criterios" in incluir:
        secao("Critérios de aceite")
    for c in an["criterios"] if "criterios" in incluir else []:
        p = d.add_paragraph()
        p.paragraph_format.keep_with_next = True
        r = p.add_run(f"{c['id']} – {c['titulo']}"); r.bold = True
        doc.caixa([[(l["palavra"] + " ", {"negrito": True, "cor": marca.VERMELHO}), (l["texto"], {})]
                   for l in c["linhas"]])

    # ---- casos de teste
    if "testes" in incluir:
        secao("Casos de teste")
    if "testes" in incluir and an.get("precondicao_testes"):
        p = d.add_paragraph()
        r = p.add_run("Pré-condição geral: "); r.bold = True
        p.add_run(an["precondicao_testes"])
    if "testes" in incluir:
        doc.tabela(["ID", "Cenário", "Passos", "Resultado esperado", "Ref.", "OK?"],
                   [[c["id"], c["cenario"],
                     "\n".join(f"{k}. {s}" for k, s in enumerate(c["passos"], 1)),
                     c["resultado"], c["referencia"], "☐"] for c in an["casos_teste"]],
                   [1.3, 3.0, 5.3, 4.8, 1.4, 1.2])

    # ---- pendências
    if "pendencias" in incluir and pend:
        secao("Pontos em aberto")
        for q in pend:
            p = d.add_paragraph(style="List Bullet")
            r = p.add_run(f"{q['id']} – "); r.bold = True
            p.add_run(q["pergunta"])

    destino.parent.mkdir(parents=True, exist_ok=True)
    d.save(destino)
    return destino
