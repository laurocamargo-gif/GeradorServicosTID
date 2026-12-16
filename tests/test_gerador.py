"""Testes sem IA real e sem modelo Whisper: usam um vídeo sintético e a análise de exemplo."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from docx import Document

from gerador import documento, pipeline, video
from gerador.config import Config
from gerador.ia.base import ProvedorIA
from gerador.pipeline import Interrompido, Pipeline
from gerador.projeto import Projeto

FIX = Path(__file__).parent / "fixture_romaneio"
FFMPEG = shutil.which("ffmpeg")
precisa_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg não instalado")


@pytest.fixture
def video_sintetico(tmp_path) -> Path:
    """6 s de vídeo: 2 s cinza, 2 s com um 'menu' pequeno aberto, 2 s com outra tela."""
    v = tmp_path / "teste.mp4"
    subprocess.run([
        FFMPEG, "-y", "-f", "lavfi", "-i", "color=c=gray:s=640x360:d=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-vf", "drawbox=x=50:y=40:w=60:h=40:color=white:t=fill:enable='between(t,2,4)',"
               "drawbox=x=0:y=0:w=640:h=360:color=navy:t=fill:enable='gte(t,4)'",
        "-shortest", "-pix_fmt", "yuv420p", str(v)], check=True, capture_output=True)
    return v


def test_projeto_salva_e_retoma(tmp_path, video_sintetico):
    p = Projeto.criar(str(tmp_path / "proj"), "Teste: serviço/1", str(video_sintetico), "Fulano")
    assert p.proxima_etapa() == "transcrito"
    p.concluir("transcrito")
    p.concluir("telas")
    p2 = Projeto.abrir(p.pasta)                      # reabrir do disco
    assert p2.proxima_etapa() == "analisado"
    p2.reabrir_a_partir("telas")
    assert Projeto.abrir(p.pasta).dados["concluidas"] == ["importado", "transcrito"]
    assert [x.nome for x in Projeto.listar(str(tmp_path / "proj"))] == ["Teste: serviço/1"]


@precisa_ffmpeg
def test_selecao_de_telas_detecta_menu_pequeno(video_sintetico):
    t = video.selecionar_momentos(FFMPEG, video_sintetico)
    assert any(2.0 <= x <= 3.0 for x in t), t        # menu pequeno
    assert any(4.0 <= x <= 5.0 for x in t), t        # troca de tela


def test_documento_a_partir_da_analise(tmp_path):
    an = json.loads((FIX / "ia" / "analise_final.json").read_text(encoding="utf-8"))
    destino = documento.gerar(an, FIX / "telas", tmp_path / "fig",
                              json.loads((FIX / "video.json").read_text(encoding="utf-8")),
                              tmp_path / "saida" / "doc.docx")
    d = Document(destino)
    texto = "\n".join(p.text for p in d.paragraphs)
    assert an["titulo"] in texto
    assert "1. Contexto e objetivo" in texto
    assert "Critérios de aceite" in texto and "Casos de teste" in texto
    assert "abertura" not in texto.lower() and "Transcrição" not in texto
    sec = d.sections[0]
    assert abs(sec.left_margin.cm - 1.27) < 0.01 and abs(sec.top_margin.cm - 1.27) < 0.01
    normal = d.styles["Normal"].paragraph_format
    assert normal.line_spacing == 1.5 and normal.alignment == 3   # 3 = justificado
    assert len(d.inline_shapes) == sum(1 for p in an["passos"] if p["figura"])
    assert len(list((tmp_path / "fig").glob("*.png"))) == len(d.inline_shapes)


def test_figura_ignora_coordenadas_invalidas(tmp_path):
    tela = next((FIX / "telas").glob("*.png"))
    fig = {"tela": tela.name, "legenda": "x", "recorte": [5000, 5000, 6000, 6000], "destaques": [[-10, -10, 3, 3]]}
    out = documento.montar_figura(tela, fig, tmp_path / "f.png")
    assert out.exists()


class IAFalsa(ProvedorIA):
    nome = "falsa"

    def __init__(self):
        self.chamadas = []

    def verificar(self):
        return "ok"

    def gerar_json(self, prompt, esquema, pasta_trabalho, log):
        self.chamadas.append(prompt)
        arq = "analise_inicial.json" if len(self.chamadas) == 1 else "analise_final.json"
        return json.loads((FIX / "ia" / arq).read_text(encoding="utf-8"))


@precisa_ffmpeg
def test_pipeline_completo_com_pausa_nas_perguntas(tmp_path, video_sintetico, monkeypatch):
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    monkeypatch.setattr(pipeline.transcricao, "transcrever",
                        lambda *a, **k: [{"inicio": 0.0, "fim": 5.0, "texto": "teste de fala"}])
    cfg = Config(pasta_projetos=str(tmp_path / "proj"), caminho_ffmpeg=FFMPEG)
    p = Projeto.criar(cfg.pasta_projetos, "Romaneio", str(video_sintetico), "Maria")

    with pytest.raises(Interrompido):
        Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() == "respondido"
    assert list((p.pasta / "telas").glob("*.png")) and (p.pasta / "transcricao.json").exists()

    Pipeline(p, cfg).salvar_respostas({"P01": "Sim"}, finalizar=False)   # salvar e continuar depois
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() == "respondido" and p.dados["respostas"] == {"P01": "Sim"}

    Pipeline(p, cfg).salvar_respostas({"P01": "Sim"}, finalizar=True)
    Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() is None
    assert (p.pasta / p.dados["documento"]).exists()
    assert "Solicitante: Maria" in (p.pasta / "saida" / "abertura.txt").read_text(encoding="utf-8")
    assert "Sim" in ia.chamadas[1]                   # resposta chegou à IA


def test_localiza_claude_fora_do_path(tmp_path, monkeypatch):
    from gerador import config
    monkeypatch.setattr(config.shutil, "which", lambda nome: None)
    monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    assert config.localizar_claude() is None
    exe = tmp_path / ".local" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert config.localizar_claude() == str(exe)


def test_excluir_servico(tmp_path, video_sintetico, monkeypatch):
    enviados = []
    import send2trash
    monkeypatch.setattr(send2trash, "send2trash", lambda caminho: enviados.append(caminho))
    base = str(tmp_path / "proj")
    p = Projeto.criar(base, "Apagar", str(video_sintetico))
    p.excluir()                                       # padrão: vai para a Lixeira
    assert enviados == [str(p.pasta)]
    p.excluir(definitivo=True)
    assert not p.pasta.exists() and Projeto.listar(base) == []


# ---------------------------------------------------------------- vídeo por link
@pytest.fixture
def servidor_video(tmp_path, video_sintetico):
    """Servidor HTTP local com o vídeo direto e uma página HTML que exibe o vídeo."""
    import functools
    import http.server
    import threading
    raiz = tmp_path / "www"
    raiz.mkdir()
    shutil.copy(video_sintetico, raiz / "demo.mp4")
    (raiz / "pagina.html").write_text(
        '<html><head><title>Demonstração do serviço</title></head><body>'
        '<video controls><source src="demo.mp4" type="video/mp4"></video></body></html>', encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(raiz))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def _sem_proxy_para_localhost(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


def test_link_valido():
    from gerador.download import link_valido
    assert link_valido("https://ferramenta.tid.com.br/v/abc123")
    assert not link_valido("ferramenta.tid.com.br/v/abc")
    assert not link_valido("C:\\videos\\a.mp4")


@precisa_ffmpeg
@pytest.mark.parametrize("caminho", ["demo.mp4", "pagina.html"])
def test_baixar_link_direto_e_pagina(tmp_path, servidor_video, caminho):
    from gerador import download
    url = f"{servidor_video}/{caminho}"
    info = download.informacoes(url, FFMPEG)
    assert info["duracao"] is None or 5 <= info["duracao"] <= 7
    arq = download.baixar(url, tmp_path / "baixado", FFMPEG)
    assert arq.exists() and arq.stat().st_size > 1000
    assert video.duracao(FFMPEG, arq) == pytest.approx(6, abs=0.5)


def test_link_sem_video_da_erro_amigavel(servidor_video):
    from gerador import download
    with pytest.raises(download.ErroDownload, match="404|Não encontrei um vídeo|Não foi possível"):
        download.informacoes(f"{servidor_video}/nao-existe.html")


@precisa_ffmpeg
def test_pipeline_a_partir_de_link(tmp_path, servidor_video, monkeypatch):
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    monkeypatch.setattr(pipeline.transcricao, "transcrever",
                        lambda *a, **k: [{"inicio": 0.0, "fim": 5.0, "texto": "teste"}])
    cfg = Config(pasta_projetos=str(tmp_path / "proj"), caminho_ffmpeg=FFMPEG)
    p = Projeto.criar_de_link(cfg.pasta_projetos, "Via link", f"{servidor_video}/pagina.html", "Ana")
    assert p.proxima_etapa() == "importado"
    with pytest.raises(Interrompido):              # para nas perguntas
        Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert p.concluida("importado") and p.video.exists()
    assert p.origem_url.endswith("pagina.html")


def test_titulo_da_pagina_sem_sufixo(servidor_video):
    from gerador import download
    assert download.informacoes(f"{servidor_video}/pagina.html")["titulo"] == "Demonstração do serviço"


def test_link_404_explica(servidor_video):
    from gerador import download
    with pytest.raises(download.ErroDownload, match="404"):
        download.informacoes(f"{servidor_video}/nao-existe.html")


# ---------------------------------------------------------------- chamado (arquivo base64)
def _png(w, h, cor):
    import base64 as b64, io
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (w, h), cor).save(buf, "PNG")
    return b64.b64encode(buf.getvalue()).decode()


@pytest.fixture
def arquivo_chamado(tmp_path) -> Path:
    """Chamado fictício no formato exportado: base64 do HTML, começando no meio de um bloco."""
    import base64 as b64
    assin, tela, icone = _png(900, 160, "darkred"), _png(800, 450, "lightgray"), _png(16, 16, "blue")
    html_ = (
        '<h3>Resposta enviada</h3><p>Bom dia Ana,</p><p>Podemos manter o campo opcional e só avisar. Pode ser?</p>'
        f'<p>Atenciosamente,</p><p><img src="data:image/png;base64,{assin}" data-filename="Assinatura.png"></p>'
        '<p>A situação do chamado mudou de <b>Aberto</b> para <b>Aguardando cliente</b>.</p><hr />'
        '<h3>Comentário</h3><p>Cliente : Empresa Exemplo&nbsp;</p>'
        '<p>Caminho: Financeiro &gt; Contas a Pagar &gt; Movimentos &gt; Títulos</p><p>App.: FINANCEIRO.EXE</p>'
        f'<p>Tornar obrigatório o campo Centro de Custo.</p><p><img src="data:image/png;base64,{tela}" alt=""></p>'
        f'<p><img src="data:image/png;base64,{icone}"></p><hr />'
        '<h3>Resposta do solicitante</h3><div>Pode ser assim, obrigado.</div><div>Att</div><div>Ana Souza</div>'
        '<div>Em 3 de nov. de 2026, à(s) 10:00, Solicitação - TIDSoftware &lt;sol@exemplo.com&gt; escreveu:</div><hr />'
        '<h3>Resposta enviada</h3><p>Ok.</p><p>Atenciosamente,</p>'
        f'<p><img src="data:image/png;base64,{assin}" data-filename="Assinatura.png"></p><hr />'
        '<h3>Comentário</h3><p>Propósito: Avisar quando o Centro de Custo não for informado</p><p>Solicitante: Ana</p>'
        '<p>Tem anexo?: Possui detalhamento</p>')
    codificado = b64.b64encode(html_.encode("utf-8")).decode()
    arq = tmp_path / "Chamado_99999_.txt"
    arq.write_text(codificado[3:], encoding="ascii")        # como o real: começa no meio de um bloco
    return arq


def test_chamado_extrai_texto_campos_e_imagens(arquivo_chamado, tmp_path):
    from gerador import chamado
    d = chamado.extrair(arquivo_chamado, tmp_path / "imgs")
    assert d["numero"] == "99999"
    assert d["campos"]["cliente"] == "Empresa Exemplo"
    assert d["campos"]["caminho"] == "Financeiro > Contas a Pagar > Movimentos > Títulos"
    assert d["campos"]["solicitante"] == "Ana"
    assert d["campos"]["proposito"].startswith("Avisar quando")
    # só a captura de tela: assinatura (repetida, depois de "Atenciosamente") e ícone pequeno ficam de fora
    assert [i["arquivo"] for i in d["imagens"]] == ["imagem_01.png"]
    assert (tmp_path / "imgs" / "imagem_01.png").exists()
    texto = chamado.como_texto(d)
    assert "Pode ser assim" in texto and "Em 3 de nov. de 2026" in texto
    assert "[imagem anexada: telas_grade/imagem_01.png]" in texto
    assert "Resposta enviada" in d["eventos"][0]["titulo"]      # o 1º bloco cortado ainda é lido


def test_chamado_invalido(tmp_path):
    from gerador import chamado
    arq = tmp_path / "x.txt"
    arq.write_text("isto não é um chamado!!", encoding="utf-8")
    with pytest.raises(chamado.ErroChamado):
        chamado.extrair(arq)


def test_pipeline_a_partir_de_chamado(tmp_path, arquivo_chamado, monkeypatch):
    """Padrão (sugestões desligadas): fiel ao chamado, sem perguntas, direto ao documento."""
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    cfg = Config(pasta_projetos=str(tmp_path / "proj"))
    p = Projeto.criar_de_chamado(cfg.pasta_projetos, "Chamado 99999", str(arquivo_chamado), "")
    assert p.tipo == "chamado" and p.rotulo("transcrito") == "Histórico do chamado lido"
    assert p.dados["chamado_sugestoes"] is False
    Pipeline(p, cfg).executar()                     # a análise de exemplo tem perguntas, mas são descartadas
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() is None and len(ia.chamadas) == 1
    assert (p.pasta / "chamado.txt").exists() and (p.pasta / "telas_grade" / "imagem_01.png").exists()
    pr = ia.chamadas[0]
    assert "Histórico do chamado" in pr and "Empresa Exemplo" in pr and "telas_grade/imagem_01.png" in pr
    assert "FIDELIDADE AO CHAMADO" in pr and "Copie LITERALMENTE" in pr
    assert "MODO: FIEL AO CHAMADO" in pr and "SUGESTÕES DA IA ATIVADAS" not in pr
    # a abertura usa literalmente o rascunho escrito no chamado, não o que a IA devolveu
    abertura = (p.pasta / "saida" / "abertura.txt").read_text(encoding="utf-8")
    assert "Propósito: Avisar quando o Centro de Custo não for informado" in abertura
    assert "Caminho: Financeiro > Contas a Pagar > Movimentos > Títulos" in abertura
    assert "Solicitante: Ana" in abertura and "Tem anexo?: Possui detalhamento" in abertura
    d = Document(p.pasta / p.dados["documento"])
    assert any("Chamado 99999" in c.text for t in d.tables for r in t.rows for c in r.cells)
    assert not (p.ler_json("ia/analise_final.json") or {}).get("perguntas")


def test_pipeline_chamado_com_sugestoes_da_ia(tmp_path, arquivo_chamado, monkeypatch):
    """Sugestões ligadas: a IA pode perguntar; a abertura continua literal do chamado."""
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    cfg = Config(pasta_projetos=str(tmp_path / "proj"))
    p = Projeto.criar_de_chamado(cfg.pasta_projetos, "Chamado 99999", str(arquivo_chamado), "", sugestoes=True)
    with pytest.raises(Interrompido):              # para nas perguntas sugeridas
        Pipeline(p, cfg).executar()
    assert "SUGESTÕES DA IA ATIVADAS" in ia.chamadas[0] and "MODO: FIEL AO CHAMADO" not in ia.chamadas[0]
    Pipeline(p, cfg).salvar_respostas({}, finalizar=True)
    Pipeline(p, cfg).executar()
    assert "FIDELIDADE AO CHAMADO" in ia.chamadas[1]            # também na análise final
    p = Projeto.abrir(p.pasta)
    assert "Propósito: Avisar quando o Centro de Custo não for informado" in \
        (p.pasta / "saida" / "abertura.txt").read_text(encoding="utf-8")


# ---------------------------------------------------------------- IA pela API (sem chamadas reais)
def test_esquema_compativel_com_saida_estruturada():
    from gerador.ia import esquema
    from gerador.ia.claude_api import esquema_para_api
    s = json.dumps(esquema_para_api(esquema.ANALISE))
    assert "minItems" not in s and "maxItems" not in s and '"type": [' not in s
    assert esquema.ANALISE["properties"]["passos"]["items"]["properties"]["figura"]["type"] == ["object", "null"]  # original intacto


def test_endpoint_foundry():
    from gerador.ia.claude_api import normalizar_endpoint
    assert normalizar_endpoint("https://tid-x.services.ai.azure.com/anthropic/v1/messages") == {"resource": "tid-x"}
    # endpoint do projeto, copiado do portal: não serve para o Claude; usa só o recurso
    assert normalizar_endpoint("https://tid-x.services.ai.azure.com/api/projects/meu-projeto") == {"resource": "tid-x"}
    assert normalizar_endpoint("https://tid-x.cognitiveservices.azure.com/") == {"resource": "tid-x"}
    assert normalizar_endpoint("https://gw.empresa.com/x/anthropic/v1/messages") == \
        {"base_url": "https://gw.empresa.com/x/anthropic/"}
    assert normalizar_endpoint("tid-x") == {"resource": "tid-x"}
    assert normalizar_endpoint("") == {}


def test_chave_criptografada_e_provedores():
    from gerador import segredo
    from gerador.ia import criar_provedor
    from gerador.ia.claude_api import ClaudeAPI
    c = segredo.cifrar("sk-ant-123")
    assert "sk-ant-123" not in c and segredo.decifrar(c) == "sk-ant-123"
    assert segredo.decifrar("lixo") == ""
    cfg = Config(provedor_ia="claude_api", api_chave=c, api_qualidade="economico")
    p = criar_provedor(cfg)
    assert isinstance(p, ClaudeAPI) and p.modelo == "claude-haiku-5-5" and p.chave == "sk-ant-123"
    cfg = Config(provedor_ia="foundry", foundry_chave=c, foundry_endpoint="rec", foundry_implantacao="claude-opus-5-5")
    assert criar_provedor(cfg).modelo == "claude-opus-5-5"


def test_api_anexa_telas_e_le_json(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    from gerador.ia.claude_api import ClaudeAPI
    (tmp_path / "telas_grade").mkdir()
    shutil.copy(next((FIX / "telas").glob("*.png")), tmp_path / "telas_grade" / "tela_00010.png")
    enviado = {}

    class Fluxo:
        def __init__(self, **kw): enviado.update(kw)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get_final_message(self):
            return NS(model="claude-opus-5-5", stop_reason="end_turn", usage=None,
                      content=[NS(type="text", text='{"ok": true}')])

    cliente = NS(messages=NS(stream=lambda **kw: Fluxo(**kw)),
                 beta=NS(messages=NS(stream=lambda **kw: Fluxo(**kw))))
    p = ClaudeAPI("anthropic", "sk-ant-x", "claude-opus-5-5")
    monkeypatch.setattr(p, "_cliente", lambda: cliente)
    r = p.gerar_json("Telas. Abra TODAS com a ferramenta Read antes de responder:\n- telas_grade/tela_00010.png",
                     {"type": "object"}, tmp_path, tmp_path / "ia" / "x.log")
    assert r == {"ok": True}
    blocos = enviado["messages"][0]["content"]
    assert "ferramenta Read" not in blocos[0]["text"]
    assert [b["type"] for b in blocos] == ["text", "text", "image"]
    assert enviado["output_config"]["format"]["type"] == "json_schema"
    assert enviado["fallbacks"] == "default"            # Opus pela API direta: modelo de reserva ligado


def test_limpa_aspas_escapadas_da_ia():
    an = {"contexto": 'botão \\"Importar\\"', "abertura": {"proposito": 'x \\"y\\"'}, "lista": ['\\"z\\"']}
    limpo = Pipeline._limpar(an)
    assert limpo["contexto"] == 'botão "Importar"' and limpo["lista"] == ['"z"']
    assert limpo["abertura"]["proposito"] == 'x "y"'


def test_figuras_com_nome_em_outro_formato(tmp_path):
    """Pela API, o modelo pode devolver 'telas_grade/tela.png', 'Imagem: tela', outra caixa…"""
    from gerador.documento import localizar_tela
    tela = next((FIX / "telas").glob("*.png"))
    for nome in (tela.name, f"telas_grade/{tela.name}", f"telas\\\\{tela.name}", f"Imagem: {tela.name}",
                 tela.stem, tela.name.upper()):
        assert localizar_tela(FIX / "telas", nome) == FIX / "telas" / tela.name, nome
    assert localizar_tela(FIX / "telas", "nao_existe.png") is None
    an = json.loads((FIX / "ia" / "analise_final.json").read_text(encoding="utf-8"))
    for p in an["passos"]:
        if p["figura"]:
            p["figura"]["tela"] = "telas_grade/" + p["figura"]["tela"]
    an["passos"][0]["figura"]["tela"] = "sumiu.png"
    avisos = []
    d = Document(documento.gerar(an, FIX / "telas", tmp_path / "fig",
                                 json.loads((FIX / "video.json").read_text(encoding="utf-8")),
                                 tmp_path / "doc.docx", avisos))
    assert len(d.inline_shapes) == sum(1 for p in an["passos"] if p["figura"]) - 1
    assert avisos and "sumiu.png" in avisos[0]


# ---------------------------------------------------------------- documento Word / PDF
@pytest.fixture
def docx_servico(tmp_path) -> Path:
    from docx.shared import Cm
    telas = sorted((FIX / "telas").glob("*.png"))
    d = Document()
    d.add_heading("Detalhamento do serviço", 1)
    d.add_paragraph("Propósito: Tornar obrigatório o campo Valor Frete no Romaneio de Entrega")
    d.add_paragraph("Caminho: Expedição > Controle de Entregas > Movimentos > Romaneio de Entrega")
    d.add_heading("Tela atual", 2)
    d.add_picture(str(telas[2]), width=Cm(12))
    d.add_paragraph("Ao clicar em OK sem Valor Frete, o sistema deve bloquear.", style="List Bullet")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Campo", "Regra"
    t.cell(1, 0).text, t.cell(1, 1).text = "Valor Frete", "Obrigatório"
    d.add_picture(str(telas[3]), width=Cm(12))
    d.add_picture(str(telas[3]), width=Cm(12))           # repetida: entra uma vez só
    arq = tmp_path / "servico.docx"
    d.save(arq)
    return arq


def _pdf_texto(caminho: Path, linhas: list[str]):
    """PDF mínimo de uma página com texto (sem depender de bibliotecas de escrita)."""
    texto = " ".join(f"({l}) Tj 0 -16 Td" for l in linhas)
    conteudo = f"BT /F1 12 Tf 50 750 Td {texto} ET".encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(conteudo) + conteudo + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % p for p in pos)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    caminho.write_bytes(out)


def test_documento_word_texto_imagens_e_campos(docx_servico, tmp_path):
    from gerador import fonte_documento as fd
    d = fd.extrair(docx_servico, tmp_path / "imgs")
    assert d["tipo"] == "Word"
    assert d["campos"]["caminho"] == "Expedição > Controle de Entregas > Movimentos > Romaneio de Entrega"
    assert d["campos"]["proposito"].startswith("Tornar obrigatório")
    t = d["texto"]
    assert "# Detalhamento do serviço" in t and "## Tela atual" in t
    assert "- Ao clicar em OK" in t and "| Valor Frete | Obrigatório |" in t
    assert [i["arquivo"] for i in d["imagens"]] == ["imagem_01.png", "imagem_02.png"]   # repetida ignorada
    assert t.index("[imagem anexada: telas_grade/imagem_01.png]") < t.index("- Ao clicar em OK")
    assert (tmp_path / "imgs" / "imagem_02.png").exists()


def test_documento_pdf_com_texto_e_escaneado(tmp_path):
    from PIL import Image
    from gerador import fonte_documento as fd
    pdf = tmp_path / "texto.pdf"
    _pdf_texto(pdf, ["Proposito: Exigir Centro de Custo", "Caminho: Financeiro > Titulos"] + ["linha de texto"] * 8)
    d = fd.extrair(pdf, tmp_path / "a")
    assert d["tipo"] == "PDF" and not d.get("digitalizado")
    assert "Exigir Centro de Custo" in d["texto"] and d["campos"]["caminho"] == "Financeiro > Titulos"
    esc = tmp_path / "escaneado.pdf"
    tela = Image.open(next((FIX / "telas").glob("*.png"))).convert("RGB")
    tela.save(esc, save_all=True, append_images=[tela.rotate(180)])
    d = fd.extrair(esc, tmp_path / "b")
    assert d["digitalizado"] and [i["arquivo"] for i in d["imagens"]] == ["pagina_01.png", "pagina_02.png"]
    assert "[imagem anexada: telas_grade/pagina_01.png]" in d["texto"]


def test_documento_formatos_invalidos(tmp_path):
    from gerador import fonte_documento as fd
    (tmp_path / "velho.doc").write_bytes(b"x")
    with pytest.raises(fd.ErroDocumento, match="salve como .docx"):
        fd.extrair(tmp_path / "velho.doc")
    (tmp_path / "quebrado.pdf").write_bytes(b"nada")
    with pytest.raises(fd.ErroDocumento):
        fd.extrair(tmp_path / "quebrado.pdf")


def test_pipeline_a_partir_de_documento(tmp_path, docx_servico, monkeypatch):
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    cfg = Config(pasta_projetos=str(tmp_path / "proj"))
    p = Projeto.criar_de_documento(cfg.pasta_projetos, "Doc", str(docx_servico), "Bia")
    assert p.tipo == "documento" and p.rotulo("transcrito") == "Texto do documento lido" and not p.sugestoes_ia
    Pipeline(p, cfg).executar()                         # modo fiel: sem perguntas, direto ao Word
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() is None
    pr = ia.chamadas[0]
    assert "FIDELIDADE AO DOCUMENTO" in pr and "MODO: FIEL AO DOCUMENTO" in pr
    assert "telas_grade/imagem_01.png" in pr and "| Valor Frete | Obrigatório |" in pr
    abertura = (p.pasta / "saida" / "abertura.txt").read_text(encoding="utf-8")
    assert "Caminho: Expedição > Controle de Entregas > Movimentos > Romaneio de Entrega" in abertura
    assert "Solicitante: Bia" in abertura
    d = Document(p.pasta / p.dados["documento"])
    assert any("Documento servico.docx" in c.text for t in d.tables for r in t.rows for c in r.cells)


# ---------------------------------------------------------------- refazer análise e versões
class IARefazer(ProvedorIA):
    """Devolve a análise de exemplo; nas refações, muda o título e informa o resumo."""
    nome = "falsa"

    def __init__(self):
        self.chamadas = []

    def verificar(self):
        return "ok"

    def gerar_json(self, prompt, esquema, pasta_trabalho, log):
        self.chamadas.append(prompt)
        an = json.loads((FIX / "ia" / "analise_final.json").read_text(encoding="utf-8"))
        an["perguntas"] = []
        if "resumo_mudancas" in esquema["properties"]:
            an["titulo"] = f"Versão refeita {len(self.chamadas)}"
            an["regras"] = an["regras"][:2]
            an["resumo_mudancas"] = "- Mantidas só RN01 e RN02"
        return an


@pytest.fixture
def servico_pronto(tmp_path, arquivo_chamado, monkeypatch):
    ia = IARefazer()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    cfg = Config(pasta_projetos=str(tmp_path / "proj"))
    p = Projeto.criar_de_chamado(cfg.pasta_projetos, "Chamado 99999", str(arquivo_chamado), "")
    Pipeline(p, cfg).executar()
    return Projeto.abrir(p.pasta), cfg, ia


def test_primeira_geracao_cria_versao_original(servico_pronto):
    p, cfg, ia = servico_pronto
    assert [v["modo"] for v in p.versoes] == ["original"] and p.versao_atual == 1
    assert (p.pasta / p.versoes[0]["documento"]).exists()
    Pipeline(p, cfg).gerar_documento()                 # gerar o Word de novo não cria versão
    assert len(Projeto.abrir(p.pasta).versoes) == 1


@pytest.mark.parametrize("modo", ["ajuste", "zero"])
def test_refazer_cria_nova_versao_com_resumo(servico_pronto, modo):
    p, cfg, ia = servico_pronto
    p.preparar_refazer(modo, "Deixe só as duas primeiras regras.")
    assert p.proxima_etapa() == ("refinado" if modo == "ajuste" else "analisado")
    Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() is None and "refazer" not in p.dados
    v = p.versoes[-1]
    assert (v["n"], v["modo"], p.versao_atual) == (2, modo, 2)
    assert v["instrucoes"] == "Deixe só as duas primeiras regras." and v["resumo"] == "- Mantidas só RN01 e RN02"
    assert len(p.ler_json("ia/analise_final.json")["regras"]) == 2
    assert "resumo_mudancas" not in p.ler_json("ia/analise_final.json")
    prompt = ia.chamadas[-1]
    assert "Deixe só as duas primeiras regras." in prompt and "FIDELIDADE AO CHAMADO" in prompt
    if modo == "ajuste":
        assert "Especificação atual (JSON)" in prompt and "Histórico do chamado" not in prompt
    else:
        assert "Histórico do chamado" in prompt and "Versão anterior" in prompt
    # a abertura literal do chamado continua valendo (a instrução não fala dela)
    assert "Propósito: Avisar quando o Centro de Custo" in (p.pasta / "saida" / "abertura.txt").read_text(encoding="utf-8")


def test_voltar_para_versao_anterior(servico_pronto):
    p, cfg, ia = servico_pronto
    original = p.ler_json("ia/analise_final.json")
    p.preparar_refazer("ajuste", "Encurte.")
    Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert p.ler_json("ia/analise_final.json") != original
    p.restaurar_versao(1)
    p = Projeto.abrir(p.pasta)
    assert p.versao_atual == 1 and p.ler_json("ia/analise_final.json") == original
    assert (p.pasta / p.dados["documento"]).exists() and len(p.versoes) == 2


def test_servico_antigo_ganha_versao_original_ao_refazer(servico_pronto):
    p, cfg, ia = servico_pronto
    shutil.rmtree(p.pasta / "versoes")
    p.dados.pop("versoes"); p.dados.pop("versao_atual"); p.salvar()   # como um serviço anterior ao recurso
    p.preparar_refazer("ajuste", "Encurte.")
    Pipeline(p, cfg).executar()
    assert [v["modo"] for v in Projeto.abrir(p.pasta).versoes] == ["original", "ajuste"]


# ---------------------------------------------------------------- várias fontes
@precisa_ffmpeg
def test_varias_fontes_video_documento_chamado(tmp_path, video_sintetico, docx_servico, arquivo_chamado, monkeypatch):
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    monkeypatch.setattr(pipeline.multiplas.transcricao, "transcrever",
                        lambda *a, **k: [{"inicio": 0.0, "fim": 5.0, "texto": "explicação no vídeo"}])
    cfg = Config(pasta_projetos=str(tmp_path / "proj"), caminho_ffmpeg=FFMPEG)
    fontes = [{"tipo": "video", "origem": str(video_sintetico)},
              {"tipo": "documento", "origem": str(docx_servico)},
              {"tipo": "chamado", "origem": str(arquivo_chamado)}]
    p = Projeto.criar_multiplo(cfg.pasta_projetos, "Três fontes", fontes, "")
    assert p.tipo == "multiplo" and [f["id"] for f in p.fontes] == ["f1", "f2", "f3"]
    assert p.proxima_etapa() == "transcrito" and p.rotulo("importado") == "Fontes importadas (3)"
    with pytest.raises(Interrompido):           # modo fiel: perguntas só de contradição (a IA de teste devolve 6)
        Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    telas = [t["arquivo"] for t in p.ler_json("video.json")["telas"]]
    assert any(t.startswith("f1_tela_") for t in telas)
    assert {"f2_imagem_01.png", "f2_imagem_02.png", "f3_imagem_01.png"} <= set(telas)
    assert all((p.pasta / "telas_grade" / t).exists() for t in telas)
    pr = ia.chamadas[0]
    assert "VÁRIAS FONTES — REGRA DE PRIORIDADE" in pr and "MODO: FIEL ÀS FONTES" in pr
    assert "## Fonte 1 – Vídeo" in pr and "[COMPLEMENTA]" in pr and "explicação no vídeo" in pr
    assert "## Fonte 2 – Documento (servico.docx)  [DEFINE O SERVIÇO]" in pr
    assert "telas_grade/f2_imagem_01.png" in pr and "telas_grade/f3_imagem_01.png" in pr
    assert "Copie LITERALMENTE" in pr and "Quando algo importante não estiver claro" not in pr
    Pipeline(p, cfg).salvar_respostas({}, finalizar=True)
    Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert p.proxima_etapa() is None and [v["modo"] for v in p.versoes] == ["original"]
    abertura = (p.pasta / "saida" / "abertura.txt").read_text(encoding="utf-8")
    assert "Propósito: Avisar quando o Centro de Custo" in abertura      # o chamado vem antes do documento
    d = Document(p.pasta / p.dados["documento"])
    origem = next(c.text for t in d.tables for r in t.rows for c in r.cells if c.text.startswith("Várias fontes"))
    assert "Vídeo teste.mp4" in origem and "Documento servico.docx" in origem and "Chamado" in origem


@precisa_ffmpeg
def test_varias_fontes_com_link_retoma_download(tmp_path, servidor_video, docx_servico, monkeypatch):
    ia = IAFalsa()
    monkeypatch.setattr(pipeline, "criar_provedor", lambda cfg: ia)
    monkeypatch.setattr(pipeline.multiplas.transcricao, "transcrever",
                        lambda *a, **k: [{"inicio": 0.0, "fim": 5.0, "texto": "fala"}])
    cfg = Config(pasta_projetos=str(tmp_path / "proj"), caminho_ffmpeg=FFMPEG)
    p = Projeto.criar_multiplo(cfg.pasta_projetos, "Link + doc",
                               [{"tipo": "link", "origem": f"{servidor_video}/demo.mp4"},
                                {"tipo": "documento", "origem": str(docx_servico)}], "", sugestoes=True)
    assert p.proxima_etapa() == "importado"                # o link ainda precisa ser baixado
    with pytest.raises(Interrompido):
        Pipeline(p, cfg).executar()
    p = Projeto.abrir(p.pasta)
    assert (p.pasta / p.fontes[0]["arquivo"]).exists() and "SUGESTÕES DA IA ATIVADAS" in ia.chamadas[0]
    assert all(f["feito"] == ["importado", "lido", "imagens"] for f in p.fontes)


def test_varias_fontes_pede_ao_menos_duas(tmp_path, docx_servico):
    with pytest.raises(ValueError):
        Projeto.criar_multiplo(str(tmp_path), "x", [{"tipo": "documento", "origem": str(docx_servico)}])


# ---------------------------------------------------------------- estabilidade da interface
def test_progresso_atualiza_a_tela_so_na_thread_principal(tmp_path, video_sintetico, monkeypatch):
    """Regressão: uma lambda ligada ao sinal de progresso redesenhava a tela a partir da thread de
    processamento, o que fecha o programa de forma aleatória no Windows."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication
    from gerador import gui

    class PipelineFalso:
        def __init__(self, projeto, cfg, aviso):
            self.aviso = aviso
        def executar(self):
            for i in range(20):
                self.aviso("Transcrevendo o áudio…", i / 20)
        def cancelar(self):
            pass

    monkeypatch.setattr(gui, "Pipeline", PipelineFalso)
    app = QApplication.instance() or QApplication([])
    Config(pasta_projetos=str(tmp_path / "proj")).salvar()
    w = gui.Janela()
    principal = QThread.currentThread()
    threads = []
    original = w.p_proj.mostrar
    monkeypatch.setattr(w.p_proj, "mostrar", lambda *a, **k: (threads.append(QThread.currentThread()), original(*a, **k)))
    w.projeto = Projeto.criar(str(tmp_path / "proj"), "Teste", str(video_sintetico))
    w._executar()
    import time
    limite = time.time() + 10
    while w._rodando() and time.time() < limite:
        app.processEvents(); time.sleep(0.01)
    assert not w._rodando() and threads
    assert all(t is principal for t in threads)
    w.close()


# ---------------------------------------------------------------- Word por partes
def _titulos_secoes(d):
    import re
    return [p.text for p in d.paragraphs if re.match(r"^\d+\. ", p.text)]


def test_documento_parcial_so_com_as_secoes_do_modelo(tmp_path):
    an = json.loads((FIX / "ia" / "analise_final.json").read_text(encoding="utf-8"))
    info = json.loads((FIX / "video.json").read_text(encoding="utf-8"))
    sol = Document(documento.gerar(an, FIX / "telas", tmp_path / "fig", info, tmp_path / "sol.docx",
                                   secoes=["contexto", "caminho"], modelo="Solicitações"))
    assert _titulos_secoes(sol) == ["1. Contexto e objetivo", "2. Caminho no sistema"]
    assert len(sol.tables) >= 2                       # identificação + situação atual/desejada
    assert len(sol.inline_shapes) == sum(1 for p in an["passos"] if p["figura"])   # todas as figuras do caminho
    tst = Document(documento.gerar(an, FIX / "telas", tmp_path / "fig", info, tmp_path / "tst.docx",
                                   secoes=["caminho", "criterios", "testes"], modelo="Testes"))
    assert _titulos_secoes(tst) == ["1. Caminho no sistema", "2. Critérios de aceite", "3. Casos de teste"]
    so_testes = Document(documento.gerar(an, FIX / "telas", tmp_path / "fig", info, tmp_path / "t.docx",
                                         secoes=["testes"]))
    assert _titulos_secoes(so_testes) == ["1. Casos de teste"] and len(so_testes.inline_shapes) == 0
    texto = "\n".join(p.text for p in so_testes.paragraphs)
    assert an["titulo"] in texto and "Regras de negócio" not in texto


def test_nome_do_arquivo_por_modelo():
    assert documento.nome_arquivo("Frete: ajuste") == "Especificacao - Frete ajuste.docx"
    assert documento.nome_arquivo("X", "Desenvolvimento", list(documento.TODAS)) == "Especificacao - X.docx"
    assert documento.nome_arquivo("X", "Solicitações", ["contexto"]) == "Especificacao - X - Solicitações.docx"
    assert documento.nome_arquivo("X", "", ["contexto"]) == "Especificacao - X - Personalizado.docx"


def test_modelo_padrao_do_computador_e_varios_modelos(servico_pronto, tmp_path, monkeypatch):
    p, cfg, ia = servico_pronto
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    cfg.modelo_padrao = "Solicitações"; cfg.salvar()
    assert Config.carregar().modelo()["secoes"] == ["contexto", "caminho"]
    Pipeline(p, cfg).gerar_documento()
    p = Projeto.abrir(p.pasta)
    assert p.dados["documento"].endswith(" - Solicitações.docx")
    assert _titulos_secoes(Document(p.pasta / p.dados["documento"])) == \
        ["1. Contexto e objetivo", "2. Caminho no sistema"]
    chamadas = len(ia.chamadas)
    arqs = Pipeline(p, cfg).gerar_word([cfg.modelo("Testes"), cfg.modelo("Desenvolvimento")])
    assert len(ia.chamadas) == chamadas                # sem chamar a IA de novo
    assert [a.name.endswith(" - Testes.docx") for a in arqs] == [True, False]
    assert all(a.exists() for a in arqs)
    assert cfg.modelo("Não existe")["nome"] == cfg.modelos_documento[0]["nome"]


def test_dialogos_de_modelos_e_gerar_word(servico_pronto, tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from PySide6.QtWidgets import QApplication
    from gerador import gui
    QApplication.instance() or QApplication([])
    p, cfg, ia = servico_pronto
    dm = gui.DialogoModelos(cfg.modelos_documento)
    dm._novo(); dm.nome.setText("Comercial"); dm._renomear("Comercial")
    dm.caixas["regras"].setChecked(True)
    assert dm.modelos[-1] == {"nome": "Comercial", "secoes": ["contexto", "caminho", "regras"]}
    assert cfg.modelos_documento[-1]["nome"] != "Comercial"      # edita uma cópia
    dg = gui.DialogoGerarWord(p, cfg)
    assert [m["nome"] for m in dg.escolhidos()] == [cfg.modelo_padrao]
    dg.marcados["Testes"][0].setChecked(True)
    dg.personal.setChecked(True)
    dg._gerar()
    nomes = sorted(a.name for a in (p.pasta / "saida").glob("*.docx"))
    assert any(n.endswith(" - Testes.docx") for n in nomes)
    assert any(n.endswith(" - Personalizado.docx") for n in nomes)
