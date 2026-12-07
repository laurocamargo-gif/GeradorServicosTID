"""Leitura do arquivo de chamado exportado pela equipe de solicitações.

Formato: o arquivo .txt contém, em base64, o HTML do histórico do chamado. Cada evento
é um bloco "<h3>Título</h3> conteúdo" separado por "<hr />" (Comentário, Resposta enviada,
Resposta do solicitante, mudanças de situação…). As imagens vêm embutidas como data URI.
O arquivo pode começar no meio de um bloco de 4 caracteres do base64 (sem o início do HTML);
por isso testamos os 4 alinhamentos possíveis e ficamos com o que gera texto válido.
"""
import base64
import hashlib
import html
import io
import re
from pathlib import Path

from PIL import Image


class ErroChamado(RuntimeError):
    pass


# ------------------------------------------------------------------ decodificação
def decodificar(arquivo: Path) -> str:
    bruto = Path(arquivo).read_bytes()
    texto = bruto.decode("utf-8", errors="ignore")
    if "<h3" in texto or "<p>" in texto:          # já é HTML (não está em base64)
        return texto
    limpo = re.sub(r"[^A-Za-z0-9+/=_-]", "", texto).rstrip("=")
    if len(limpo) < 16:
        raise ErroChamado("O arquivo está vazio ou não é um chamado.")
    melhor = None
    for desloc in range(4):
        trecho = limpo[desloc:]
        trecho = trecho[: len(trecho) // 4 * 4]
        try:
            dados = base64.b64decode(trecho.replace("-", "+").replace("_", "/"))
        except ValueError:
            continue
        html_txt = dados.decode("utf-8", errors="replace")
        ruins = html_txt.count("�")
        if melhor is None or ruins < melhor[0]:
            melhor = (ruins, html_txt)
    if melhor is None or melhor[0] > len(melhor[1]) * 0.01 or "<" not in melhor[1]:
        raise ErroChamado("Não foi possível ler o arquivo: ele não parece ser um chamado exportado em base64.")
    return melhor[1]


# ------------------------------------------------------------------ texto
def _texto(trecho_html: str) -> str:
    t = re.sub(r"<!--.*?-->", "", trecho_html, flags=re.S)
    t = re.sub(r"<(script|style|head)[^>]*>.*?</\1>", "", t, flags=re.S | re.I)
    t = re.sub(r"<img[^>]*>", "", t)
    t = re.sub(r"<[^>]*$", "", t)            # tag cortada no fim do arquivo (ex.: "…detalhamento</")
    t = re.sub(r"<br\s*/?>|</(p|div|li|tr|h\d|section|blockquote)>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    linhas = [l.strip() for l in t.splitlines()]
    return "\n".join(l for l in linhas if l and l != ".")


ROTULOS_CAMPOS = (("Cliente", "cliente"), ("Caminho", "caminho"), ("App.", "app"),
                  ("Solicitante", "solicitante"), ("Propósito", "proposito"),
                  ("Descrição", "descricao"), ("Tem anexo?", "tem_anexo"))


def extrair_campos(texto: str) -> dict:
    """Linhas no padrão de abertura TID ("Propósito: …", "Caminho: …"): o rascunho já escrito."""
    campos = {}
    for rotulo, chave in ROTULOS_CAMPOS:
        m = re.search(rf"^\s*{re.escape(rotulo)}\s*:\s*(.+)$", texto, flags=re.M)
        if m and m.group(1).strip():
            campos[chave] = m.group(1).strip()
    return campos


_IMG = re.compile(r'<img[^>]*src="data:image/([a-zA-Z]+);base64,([^"]+)"[^>]*>')


def extrair(arquivo: Path, pasta_imagens: Path | None = None) -> dict:
    """Devolve número, eventos (na ordem do arquivo), texto para a IA e imagens úteis."""
    h = decodificar(arquivo)
    m = re.search(r"(\d{3,})", Path(arquivo).stem)
    numero = m.group(1) if m else ""

    blocos = re.split(r"<hr\s*/?>", h)
    eventos, imagens, vistos = [], [], {}
    for bloco in blocos:
        mt = re.search(r"<h3[^>]*>(.*?)</h3>", bloco, flags=re.S) or re.match(r"\s*>?([^<]{3,80})</h3>", bloco)
        titulo = _texto(mt.group(1)) if mt else ""
        corpo = bloco[mt.end():] if mt else bloco
        # A linha "Em 9 de nov. de 2026, … escreveu:" fica: é a única pista de data do evento.
        corpo_txt = _texto(corpo)
        if not titulo and not corpo_txt and not _IMG.search(corpo):
            continue
        ev = {"titulo": titulo or "Evento", "texto": corpo_txt, "imagens": []}
        # Imagens: ignora assinaturas (depois de "Atenciosamente") e repetidas.
        pos_assin = min([p for p in (corpo.find("Atenciosamente"), corpo.find("Att\n")) if p >= 0] or [10 ** 9])
        for mi in _IMG.finditer(corpo):
            b64 = mi.group(2)
            dados = base64.b64decode(b64 + "=" * (-len(b64) % 4))
            chave = hashlib.sha1(dados).hexdigest()
            assinatura = mi.start() > pos_assin
            vistos[chave] = vistos.get(chave, 0) + 1
            imagens.append({"hash": chave, "dados": dados, "evento": len(eventos), "assinatura": assinatura})
        eventos.append(ev)

    uteis, salvos = [], set()
    for im in imagens:
        if im["assinatura"] or vistos[im["hash"]] > 1 or im["hash"] in salvos:
            continue
        salvos.add(im["hash"])
        try:
            pil = Image.open(io.BytesIO(im["dados"])).convert("RGB")
        except Exception:
            continue
        if pil.width < 120 or pil.height < 60:       # ícones, emojis
            continue
        nome = f"imagem_{len(uteis) + 1:02d}.png"
        if pasta_imagens:
            pasta_imagens.mkdir(parents=True, exist_ok=True)
            pil.save(pasta_imagens / nome)
        eventos[im["evento"]]["imagens"].append(nome)
        uteis.append({"arquivo": nome, "largura": pil.width, "altura": pil.height,
                      "evento": eventos[im["evento"]]["titulo"]})

    campos = extrair_campos("\n".join(e["texto"] for e in eventos))
    if not eventos:
        raise ErroChamado("Nenhuma mensagem foi encontrada no chamado.")
    return {"numero": numero, "eventos": eventos, "imagens": uteis, "campos": campos}


def como_texto(dados: dict) -> str:
    """Texto do chamado para a IA, evento a evento, com as imagens citadas no lugar."""
    partes = []
    for i, ev in enumerate(dados["eventos"], 1):
        cab = f"### Evento {i} — {ev['titulo']}"
        corpo = ev["texto"] or "(sem texto)"
        imgs = "".join(f"\n[imagem anexada: telas_grade/{n}]" for n in ev["imagens"])
        partes.append(f"{cab}\n{corpo}{imgs}")
    return "\n\n".join(partes)


def resumo(dados: dict) -> str:
    c = dados["campos"]
    itens = [f"Chamado {dados['numero']}" if dados["numero"] else "Chamado"]
    if c.get("cliente"):
        itens.append(f"Cliente: {c['cliente']}")
    itens.append(f"{len(dados['eventos'])} mensagens")
    itens.append(f"{len(dados['imagens'])} imagens")
    return "  •  ".join(itens)
