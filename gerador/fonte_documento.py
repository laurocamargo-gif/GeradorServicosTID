"""Leitura de um documento pronto (Word .docx ou PDF) como fonte do serviço.

Extrai o texto na ordem do documento (títulos, parágrafos, listas e tabelas) e as imagens,
marcando no texto o ponto em que cada imagem aparece ("[imagem anexada: telas_grade/imagem_01.png]"),
para que a IA saiba a que trecho cada figura se refere. PDF escaneado (sem texto) tem as
páginas renderizadas como imagens, que a IA lê visualmente.
"""
import hashlib
import io
import re
from pathlib import Path

from PIL import Image

from .chamado import extrair_campos

EXTENSOES = (".docx", ".pdf")
LIMITE_IMAGENS = 40           # a API aceita até 100 imagens por pedido; 40 já cobre bem um documento
MIN_LARGURA, MIN_ALTURA = 120, 60   # menores que isso: ícones, marcadores, logotipos pequenos


class ErroDocumento(RuntimeError):
    pass


class _Coletor:
    """Guarda as imagens úteis (sem repetidas e sem ícones) e devolve o marcador para o texto."""

    def __init__(self, pasta: Path | None):
        self.pasta = pasta
        self.imagens: list[dict] = []
        self.vistos: set[str] = set()
        self.ignoradas = 0

    def adicionar(self, dados: bytes, contexto: str, nome_base: str = "imagem") -> str:
        chave = hashlib.sha1(dados).hexdigest()
        if chave in self.vistos:
            return ""
        self.vistos.add(chave)
        try:
            pil = Image.open(io.BytesIO(dados))
            pil.load()
            pil = pil.convert("RGB")
        except Exception:
            self.ignoradas += 1            # formatos que o Pillow não abre (ex.: EMF/WMF do Word)
            return ""
        if pil.width < MIN_LARGURA or pil.height < MIN_ALTURA or len(self.imagens) >= LIMITE_IMAGENS:
            self.ignoradas += 1
            return ""
        nome = f"{nome_base}_{len(self.imagens) + 1:02d}.png"
        if self.pasta:
            self.pasta.mkdir(parents=True, exist_ok=True)
            pil.save(self.pasta / nome)
        self.imagens.append({"arquivo": nome, "largura": pil.width, "altura": pil.height,
                             "evento": contexto[:80] or "documento"})
        return f"[imagem anexada: telas_grade/{nome}]"


# ------------------------------------------------------------------ Word
def _ler_docx(arq: Path, col: _Coletor) -> dict:
    from docx import Document
    from docx.oxml.ns import qn

    doc = Document(str(arq))
    linhas: list[str] = []
    secao = ""
    paragrafos = 0

    def imagens_do(elemento) -> list[str]:
        marcas = []
        ids = [b.get(qn("r:embed")) for b in elemento.iter(qn("a:blip"))]
        ids += [i.get(qn("r:id")) for i in elemento.iter("{urn:schemas-microsoft-com:vml}imagedata")]
        for rid in filter(None, ids):
            parte = doc.part.related_parts.get(rid)
            if parte is not None and hasattr(parte, "blob"):
                m = col.adicionar(parte.blob, secao)
                if m:
                    marcas.append(m)
        return marcas

    for el in doc.element.body.iterchildren():
        tag = el.tag.split("}")[-1]
        if tag == "p":
            estilo = el.find(qn("w:pPr"))
            nome_estilo = ""
            if estilo is not None and estilo.find(qn("w:pStyle")) is not None:
                nome_estilo = estilo.find(qn("w:pStyle")).get(qn("w:val")) or ""
            texto = "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()
            nivel = re.search(r"(?:Heading|Ttulo|Titulo|Título)\s*(\d)", nome_estilo, re.I)
            if texto:
                paragrafos += 1
                if nivel or nome_estilo.lower() in ("title", "ttulo", "titulo"):
                    n = int(nivel.group(1)) if nivel else 1
                    linhas.append("#" * min(n, 4) + " " + texto)
                    secao = texto
                elif "list" in nome_estilo.lower() or "lista" in nome_estilo.lower() \
                        or (estilo is not None and estilo.find(qn("w:numPr")) is not None):
                    linhas.append("- " + texto)
                else:
                    linhas.append(texto)
            linhas += imagens_do(el)
        elif tag == "tbl":
            for tr in el.iter(qn("w:tr")):
                celulas = ["".join(t.text or "" for t in tc.iter(qn("w:t"))).strip() for tc in tr.iter(qn("w:tc"))]
                if any(celulas):
                    linhas.append("| " + " | ".join(celulas) + " |")
            linhas += imagens_do(el)
    titulo = (doc.core_properties.title or "").strip()   # título das propriedades do arquivo, se houver
    return {"tipo": "Word", "texto": "\n".join(linhas), "titulo": titulo,
            "resumo_partes": f"{paragrafos} parágrafos"}


# ------------------------------------------------------------------ PDF
def _ler_pdf(arq: Path, col: _Coletor) -> dict:
    from pypdf import PdfReader

    try:
        leitor = PdfReader(str(arq))
    except Exception as e:
        raise ErroDocumento(f"Não foi possível abrir o PDF: {e}")
    if leitor.is_encrypted:
        try:
            leitor.decrypt("")
        except Exception:
            raise ErroDocumento("O PDF está protegido por senha. Salve uma cópia sem senha e tente de novo.")
    linhas: list[str] = []
    total_texto = 0
    for n, pagina in enumerate(leitor.pages, 1):
        try:
            texto = (pagina.extract_text() or "").strip()
        except Exception:
            texto = ""
        total_texto += len(texto)
        linhas.append(f"### Página {n}")
        if texto:
            linhas.append(texto)
        try:
            imagens = list(pagina.images)
        except Exception:
            imagens = []
        for im in imagens:
            m = col.adicionar(im.data, f"página {n}")
            if m:
                linhas.append(m)
    paginas = len(leitor.pages)
    digitalizado = total_texto < 80 * max(1, paginas) * 0.25
    if digitalizado:
        # PDF escaneado: as páginas viram imagens para a IA ler.
        import pypdfium2 as pdfium
        linhas = [l for l in linhas if not l.startswith("[imagem")]
        col.imagens.clear(); col.vistos.clear()
        pdf = pdfium.PdfDocument(str(arq))
        for n in range(min(len(pdf), LIMITE_IMAGENS)):
            img = pdf[n].render(scale=2).to_pil()
            buf = io.BytesIO(); img.save(buf, "PNG")
            m = col.adicionar(buf.getvalue(), f"página {n + 1}", "pagina")
            if m:
                linhas.insert(linhas.index(f"### Página {n + 1}") + 1, m)
        pdf.close()
    titulo = ""
    try:
        titulo = (leitor.metadata.title or "").strip() if leitor.metadata else ""
    except Exception:
        pass
    return {"tipo": "PDF" + (" digitalizado" if digitalizado else ""), "texto": "\n".join(linhas),
            "titulo": titulo, "resumo_partes": f"{paginas} página" + ("s" if paginas != 1 else ""),
            "digitalizado": digitalizado}


# ------------------------------------------------------------------ interface
def extrair(arquivo: Path, pasta_imagens: Path | None = None) -> dict:
    arquivo = Path(arquivo)
    ext = arquivo.suffix.lower()
    if ext == ".doc":
        raise ErroDocumento("Arquivos .doc (Word antigo) não são lidos. Abra no Word e salve como .docx.")
    if ext not in EXTENSOES:
        raise ErroDocumento("Use um documento Word (.docx) ou PDF.")
    col = _Coletor(pasta_imagens)
    try:
        dados = _ler_docx(arquivo, col) if ext == ".docx" else _ler_pdf(arquivo, col)
    except ErroDocumento:
        raise
    except Exception as e:
        raise ErroDocumento(f"Não foi possível ler o documento: {e}")
    if not dados["texto"].strip() and not col.imagens:
        raise ErroDocumento("O documento está vazio: não há texto nem imagens para ler.")
    dados.update({"imagens": col.imagens, "imagens_ignoradas": col.ignoradas,
                  "campos": extrair_campos(dados["texto"]), "nome_arquivo": arquivo.name})
    return dados


def como_texto(dados: dict) -> str:
    return dados["texto"]


def resumo(dados: dict) -> str:
    n = len(dados["imagens"])
    return f"{dados['tipo']}  •  {dados['resumo_partes']}  •  {n} " + ("imagem" if n == 1 else "imagens")
