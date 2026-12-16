"""Interface gráfica (PySide6): visual clean, com tema claro e escuro."""
import logging
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QObject, QPropertyAnimation, QRectF, QSize, Qt, QThread,
                            QTimer, QUrl, Signal)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QButtonGroup, QCheckBox, QRadioButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__, chamado, download, fonte_documento, marca, tema, video
from .config import Config
from .documento import SECOES, texto_abertura
from .ia import ErroIA, criar_provedor
from .ia.claude_local import ClaudeNaoEncontrado
from .pipeline import Interrompido, Pipeline
from .projeto import ETAPAS, Projeto

EXT_VIDEO = (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v")


def abrir_arquivo(caminho: Path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho)))


# ====================================================================== ícones que acompanham o tema
class _Icones:
    """Guarda (botão/rótulo, ícone, papel) para redesenhar na cor certa ao trocar o tema."""

    def __init__(self):
        self.itens = []

    def cor(self, papel: str) -> str:
        return {"primario": tema.T["primaria_texto"], "fantasma": tema.T["suave"], "suave": tema.T["fraco"],
                "destaque": tema.T["primaria"], "erro": tema.T["erro"]}.get(papel, tema.T["texto"])

    def aplicar(self, w, nome: str, papel: str = "normal", tam: int = 18):
        self.itens.append((w, nome, papel, tam))
        self._pintar(w, nome, papel, tam)

    def _pintar(self, w, nome, papel, tam):
        if isinstance(w, QLabel):
            w.setPixmap(tema.pixmap(nome, self.cor(papel), tam))
        else:
            w.setIcon(tema.icone(nome, self.cor(papel), tam))
            w.setIconSize(QSize(tam, tam))

    def atualizar(self):
        vivos = []
        for w, nome, papel, tam in self.itens:
            try:
                self._pintar(w, nome, papel, tam)
                vivos.append((w, nome, papel, tam))
            except RuntimeError:          # widget já destruído
                pass
        self.itens = vivos


ICONES = _Icones()


def botao(texto: str, icone: str | None = None, papel: str = "secundario", tam: int = 16,
          icone_depois: bool = False) -> QPushButton:
    if icone and texto:                       # respiro entre o ícone e o texto
        texto = f"{texto}  " if icone_depois else f"  {texto}"
    b = QPushButton(texto)
    if icone_depois:
        b.setLayoutDirection(Qt.RightToLeft)
    if papel in ("primario", "fantasma", "icone"):
        b.setObjectName(papel)
    b.setCursor(Qt.PointingHandCursor)
    if icone:
        ICONES.aplicar(b, icone, {"primario": "primario", "fantasma": "fantasma"}.get(papel, "normal"), tam)
    return b


def rotulo(texto: str = "", nome: str | None = None, quebra: bool = False) -> QLabel:
    l = QLabel(texto)
    if nome:
        l.setObjectName(nome)
    l.setWordWrap(quebra)
    return l


def chip(texto: str, tom: str) -> QLabel:
    l = QLabel(texto)
    l.setProperty("chip", True)
    l.setProperty("tom", tom)
    l.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return l


def cartao(nome: str = "cartao", margem: int = 20) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(); f.setObjectName(nome)
    v = QVBoxLayout(f); v.setContentsMargins(margem, margem, margem, margem); v.setSpacing(10)
    return f, v


def status_projeto(p: Projeto) -> tuple[str, str]:
    prox = p.proxima_etapa()
    if prox is None:
        return "Concluído", "ok"
    if p.dados.get("erro"):
        return "Erro", "erro"
    if prox == "respondido":
        return "Aguardando respostas", "alerta"
    return "Em andamento", "andamento"


def mostrar_erro_claude(pai, msg: str):
    """Mensagem com o passo a passo e um botão para copiar o comando de instalação."""
    caixa = QMessageBox(pai)
    caixa.setIcon(QMessageBox.Warning)
    caixa.setWindowTitle("Claude Code")
    caixa.setText(msg)
    caixa.setTextInteractionFlags(Qt.TextSelectableByMouse)
    bt = caixa.addButton("Copiar comando de instalação", QMessageBox.ActionRole)
    caixa.addButton(QMessageBox.Ok)
    caixa.exec()
    if caixa.clickedButton() is bt:
        QGuiApplication.clipboard().setText("irm https://claude.ai/install.ps1 | iex")


# ====================================================================== trabalhador
class Trabalhador(QObject):
    aviso = Signal(str, float)          # -1 = indeterminado
    terminou = Signal(str, str)         # (status, mensagem)  status: ok | parado | erro | claude

    def __init__(self, projeto: Projeto, cfg: Config):
        super().__init__()
        self.pipe = Pipeline(projeto, cfg, lambda m, f=None: self.aviso.emit(m, -1.0 if f is None else f))

    def rodar(self):
        try:
            self.pipe.executar()
            self.terminou.emit("ok", "Documentação gerada.")
        except Interrompido as e:
            self.terminou.emit("parado", str(e))
        except ClaudeNaoEncontrado as e:
            self.terminou.emit("claude", str(e))
        except ErroIA as e:
            self.terminou.emit("erro", str(e))
        except Exception as e:
            traceback.print_exc()
            self.terminou.emit("erro", f"{type(e).__name__}: {e}")


# ====================================================================== componentes
class Etapas(QWidget):
    """Linha do tempo vertical das etapas, desenhada à mão (círculos ligados por uma linha)."""

    ALT = 44

    def __init__(self):
        super().__init__()
        self.estados: list[tuple[str, str]] = []     # (rótulo, feito|atual|erro|pendente)
        self.rodando = False
        self.angulo = 0
        self.timer = QTimer(self); self.timer.timeout.connect(self._girar)
        self.setMinimumHeight(self.ALT * len(ETAPAS))

    def definir(self, estados, rodando: bool):
        self.estados, self.rodando = estados, rodando
        self.setMinimumHeight(self.ALT * len(estados))
        if rodando and not self.timer.isActive():
            self.timer.start(30)
        elif not rodando:
            self.timer.stop()
        self.update()

    def _girar(self):
        self.angulo = (self.angulo + 8) % 360
        self.update()

    def paintEvent(self, _):
        T = tema.T
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r, x = 11, 14
        for i, (rot, est) in enumerate(self.estados):
            cy = i * self.ALT + self.ALT / 2
            if i < len(self.estados) - 1:                 # linha até a próxima etapa
                cor = T["sucesso"] if est == "feito" else T["borda_forte"]
                p.setPen(QPen(QColor(cor), 2)); p.drawLine(x, int(cy + r + 2), x, int(cy + self.ALT - r - 2))
            c = QRectF(x - r, cy - r, 2 * r, 2 * r)
            if est == "feito":
                p.setPen(Qt.NoPen); p.setBrush(QColor(T["sucesso"])); p.drawEllipse(c)
                p.drawPixmap(c.adjusted(5, 5, -5, -5).toRect(), tema.pixmap("check", "#FFFFFF", 12))
            elif est == "erro":
                p.setPen(Qt.NoPen); p.setBrush(QColor(T["erro"])); p.drawEllipse(c)
                p.setPen(QPen(QColor("#FFFFFF"), 2.2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(c.adjusted(7, 7, -7, -7).topLeft(), c.adjusted(7, 7, -7, -7).bottomRight())
                p.drawLine(c.adjusted(7, 7, -7, -7).topRight(), c.adjusted(7, 7, -7, -7).bottomLeft())
            elif est == "atual":
                p.setBrush(QColor(T["primaria_suave"])); p.setPen(QPen(QColor(T["primaria"]), 2)); p.drawEllipse(c)
                if self.rodando:
                    p.setPen(QPen(QColor(T["primaria"]), 2.5, Qt.SolidLine, Qt.RoundCap)); p.setBrush(Qt.NoBrush)
                    p.drawArc(c.adjusted(4, 4, -4, -4), -self.angulo * 16, 100 * 16)
                else:
                    p.setPen(Qt.NoPen); p.setBrush(QColor(T["primaria"])); p.drawEllipse(c.adjusted(7, 7, -7, -7))
            else:
                p.setBrush(QColor(T["superficie"])); p.setPen(QPen(QColor(T["borda_forte"]), 2)); p.drawEllipse(c)
            f = QFont(self.font()); f.setWeight(QFont.DemiBold if est in ("atual", "erro") else QFont.Normal)
            p.setFont(f)
            p.setPen(QColor(T["fraco"] if est == "pendente" else T["texto"]))
            p.drawText(QRectF(x + r + 14, cy - 12, self.width() - 60, 24), Qt.AlignVCenter, rot)
        p.end()


class ItemServico(QWidget):
    def __init__(self, p: Projeto):
        super().__init__()
        self.nome = p.nome
        v = QVBoxLayout(self); v.setContentsMargins(12, 10, 12, 10); v.setSpacing(6)
        n = rotulo(p.nome); n.setStyleSheet("font-weight:600; background:transparent")
        n.setWordWrap(True)
        v.addWidget(n)
        h = QHBoxLayout(); h.setSpacing(8)
        txt, tom = status_projeto(p)
        h.addWidget(chip(txt, tom))
        try:
            quando = datetime.fromisoformat(p.dados["atualizado_em"]).strftime("%d/%m %H:%M")
        except (KeyError, ValueError):
            quando = ""
        d = rotulo(quando, "fraco"); d.setStyleSheet("background:transparent")
        h.addStretch(); h.addWidget(d)
        v.addLayout(h)


class AreaVideo(QFrame):
    """Área de arrastar e soltar o vídeo (ou clicar para escolher)."""
    escolhido = Signal(str)
    TITULO = "Arraste o vídeo aqui"
    DICA = "ou clique para escolher  •  MP4, MKV, AVI, MOV, WMV"
    DIALOGO = "Vídeo do serviço"
    FILTRO = "Vídeos (*.mp4 *.mkv *.avi *.mov *.wmv *.webm *.m4v);;Todos (*.*)"
    EXTENSOES = EXT_VIDEO
    ICONE = "upload"

    def __init__(self):
        super().__init__()
        self.setObjectName("dropzone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(190)
        v = QVBoxLayout(self); v.setAlignment(Qt.AlignCenter); v.setSpacing(6)
        self.img = QLabel(); self.img.setAlignment(Qt.AlignCenter); self.img.setStyleSheet("background:transparent")
        self.t1 = rotulo("Arraste o vídeo aqui"); self.t1.setAlignment(Qt.AlignCenter)
        self.t1.setStyleSheet("font-size:12pt; font-weight:600; background:transparent")
        self.t2 = rotulo("ou clique para escolher  •  MP4, MKV, AVI, MOV, WMV", "suave"); self.t2.setAlignment(Qt.AlignCenter)
        self.t2.setStyleSheet("background:transparent"); self.t2.setWordWrap(True)
        for w in (self.img, self.t1, self.t2):
            v.addWidget(w)
        self.limpar()

    def limpar(self):
        self.caminho = ""
        self.img.clear()
        ICONES.aplicar(self.img, self.ICONE, "suave", 34)
        self.t1.setText(self.TITULO)
        self.t2.setText(self.DICA)

    def mostrar(self, caminho: str, miniatura: Path | None, duracao: float | None):
        self.caminho = caminho
        if miniatura and miniatura.exists():
            px = QPixmap(str(miniatura)).scaledToHeight(110, Qt.SmoothTransformation)
            self.img.setPixmap(px)
        self.t1.setText(Path(caminho).name)
        info = f"Duração {int(duracao // 60)}:{int(duracao % 60):02d}  •  " if duracao else ""
        self.t2.setText(info + "clique para trocar")

    def _ativo(self, sim: bool):
        self.setProperty("ativo", "true" if sim else "false")
        self.style().unpolish(self); self.style().polish(self)

    def mousePressEvent(self, _):
        arq, _ = QFileDialog.getOpenFileName(self, self.DIALOGO, "", self.FILTRO)
        if arq:
            self.escolhido.emit(arq)

    def dragEnterEvent(self, e):
        urls = e.mimeData().urls()
        if urls and urls[0].toLocalFile().lower().endswith(self.EXTENSOES):
            e.acceptProposedAction(); self._ativo(True)

    def dragLeaveEvent(self, _):
        self._ativo(False)

    def dropEvent(self, e):
        self._ativo(False)
        self.escolhido.emit(e.mimeData().urls()[0].toLocalFile())


class AreaChamado(AreaVideo):
    """Área para o arquivo de chamado exportado pela equipe de solicitações."""
    TITULO = "Arraste o arquivo do chamado aqui"
    DICA = "ou clique para escolher  •  arquivo .txt exportado do sistema de chamados"
    DIALOGO = "Arquivo do chamado"
    FILTRO = "Chamados (*.txt);;Todos (*.*)"
    EXTENSOES = (".txt",)
    ICONE = "chamado"

    def mostrar_chamado(self, caminho: str, dados: dict | None, erro: str = ""):
        import html as _html
        self.caminho = caminho if dados else ""
        self.img.clear()
        ICONES.aplicar(self.img, "chamado", "erro" if erro else "destaque", 34)
        self.t1.setText(Path(caminho).name)
        if erro:
            self.t2.setText(f"<span style='color:{tema.T['erro']}'>{_html.escape(erro)}</span>")
            return
        c = dados["campos"]
        linhas = [f"<b>{_html.escape(chamado.resumo(dados))}</b>"]
        if c.get("caminho"):
            linhas.append(_html.escape(c["caminho"]))
        linhas.append(f"<span style='color:{tema.T['fraco']}'>clique para trocar</span>")
        self.t2.setText("<br>".join(linhas))


class AreaDocumento(AreaVideo):
    """Área para um documento pronto (Word .docx ou PDF) com as alterações."""
    TITULO = "Arraste o documento aqui"
    DICA = "ou clique para escolher  •  Word (.docx) ou PDF"
    DIALOGO = "Documento do serviço"
    FILTRO = "Documentos (*.docx *.pdf);;Todos (*.*)"
    EXTENSOES = (".docx", ".pdf", ".doc")
    ICONE = "documento"

    def mostrar_documento(self, caminho: str, dados: dict | None, erro: str = ""):
        import html as _html
        self.caminho = caminho if dados else ""
        self.img.clear()
        ICONES.aplicar(self.img, "documento", "erro" if erro else "destaque", 34)
        self.t1.setText(Path(caminho).name)
        if erro:
            self.t2.setText(f"<span style='color:{tema.T['erro']}'>{_html.escape(erro)}</span>")
            return
        linhas = [f"<b>{_html.escape(fonte_documento.resumo(dados))}</b>"]
        if dados["campos"].get("caminho"):
            linhas.append(_html.escape(dados["campos"]["caminho"]))
        if dados.get("digitalizado"):
            linhas.append("PDF sem texto: as páginas serão lidas como imagens")
        linhas.append(f"<span style='color:{tema.T['fraco']}'>clique para trocar</span>")
        self.t2.setText("<br>".join(linhas))


class VerificadorLink(QObject):
    """Busca título/duração/miniatura do link em segundo plano (sem travar a tela)."""
    pronto = Signal(dict, str)        # (informações, erro)

    def __init__(self, url: str, ffmpeg: str):
        super().__init__()
        self.url, self.ffmpeg = url, ffmpeg

    def rodar(self):
        try:
            info = download.informacoes(self.url, self.ffmpeg)
        except download.ErroDownload as e:
            self.pronto.emit({}, str(e)); return
        except Exception as e:
            self.pronto.emit({}, f"Não foi possível verificar o link: {e}"); return
        if info.get("miniatura"):
            try:
                import urllib.request
                tmp = Path(tempfile.gettempdir()) / "GeradorServicosTID" / "miniatura_link"
                tmp.parent.mkdir(exist_ok=True)
                with urllib.request.urlopen(info["miniatura"], timeout=15) as r:
                    tmp.write_bytes(r.read(5_000_000))
                info["miniatura_arquivo"] = str(tmp)
            except Exception:
                pass
        self.pronto.emit(info, "")


class PainelLink(QFrame):
    """Campo para colar o link do vídeo, com verificação e prévia."""
    verificado = Signal(dict)

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.setObjectName("painel_link")
        self.setMinimumHeight(190)
        v = QVBoxLayout(self); v.setContentsMargins(22, 20, 22, 20); v.setSpacing(10)
        cab = QHBoxLayout(); ic = QLabel(); ICONES.aplicar(ic, "link", "destaque", 18); ic.setStyleSheet("background:transparent")
        cab.addWidget(ic)
        t = rotulo("Link do vídeo"); t.setStyleSheet("font-weight:600; background:transparent"); cab.addWidget(t); cab.addStretch()
        v.addLayout(cab)
        h = QHBoxLayout(); h.setSpacing(8)
        self.url = QLineEdit(); self.url.setPlaceholderText("Cole aqui o link gerado pela ferramenta de vídeos (https://…)")
        self.url.setClearButtonEnabled(True)
        self.url.returnPressed.connect(self.verificar)
        self.url.textChanged.connect(self._mudou)
        self.bt = botao("Verificar", None); self.bt.clicked.connect(self.verificar)
        h.addWidget(self.url, 1); h.addWidget(self.bt)
        v.addLayout(h)
        prev = QHBoxLayout(); prev.setSpacing(14)
        self.img = QLabel(); self.img.setStyleSheet("background:transparent"); self.img.setVisible(False)
        prev.addWidget(self.img, 0, Qt.AlignTop)
        self.estado = rotulo("O vídeo será baixado quando você clicar em Iniciar. Funciona com links diretos (.mp4) "
                             "e com páginas que exibem o vídeo. O link precisa abrir sem login.", "suave", True)
        self.estado.setStyleSheet("background:transparent")
        self.estado.setTextFormat(Qt.RichText)
        prev.addWidget(self.estado, 1)
        v.addLayout(prev)
        v.addStretch()
        self.info: dict = {}
        self._thread = None

    def _mudou(self):
        self.info = {}
        self.img.setVisible(False)

    def verificar(self):
        url = self.url.text().strip()
        if not download.link_valido(url):
            self.estado.setText(f"<span style='color:{tema.T['erro']}'>Informe um link completo, começando com https://</span>")
            return
        if self._thread:
            return
        self.bt.setEnabled(False); self.bt.setText("Verificando…")
        self.estado.setText("Verificando o link…")
        self._thread = QThread()
        self._trab = VerificadorLink(url, self.cfg.ffmpeg())
        self._trab.moveToThread(self._thread)
        self._thread.started.connect(self._trab.rodar)
        self._trab.pronto.connect(self._resultado)
        self._thread.start()

    def _resultado(self, info: dict, erro: str):
        self._thread.quit(); self._thread.wait(); self._thread = None
        self.bt.setEnabled(True); self.bt.setText("Verificar")
        if erro:
            self.info = {}
            self.img.setVisible(False)
            import html
            self.estado.setText(f"<span style='color:{tema.T['erro']}'>{html.escape(erro)}</span>".replace("\n", "<br>"))
            return
        self.info = info
        if info.get("miniatura_arquivo"):
            px = QPixmap(info["miniatura_arquivo"])
            if not px.isNull():
                self.img.setPixmap(px.scaledToHeight(90, Qt.SmoothTransformation)); self.img.setVisible(True)
        d = info.get("duracao")
        dur = f"Duração {int(d // 60)}:{int(d % 60):02d}  •  " if d else ""
        self.estado.setText(f"<span style='color:{tema.T['sucesso']}; font-weight:600'>✓ Vídeo encontrado</span><br>"
                            f"<b>{__import__('html').escape(info.get('titulo') or 'Sem título')}</b><br>"
                            f"<span style='color:{tema.T['suave']}'>{dur}será baixado ao clicar em Iniciar</span>")
        self.verificado.emit(info)

    def limpar(self):
        self.url.clear(); self.info = {}; self.img.setVisible(False)
        self.estado.setText("O vídeo será baixado quando você clicar em Iniciar. Funciona com links diretos (.mp4) "
                            "e com páginas que exibem o vídeo. O link precisa abrir sem login.")


class Toast(QLabel):
    def __init__(self, pai):
        super().__init__(pai)
        self.setObjectName("toast")
        self.efeito = QGraphicsOpacityEffect(self); self.setGraphicsEffect(self.efeito)
        self.anim = QPropertyAnimation(self.efeito, b"opacity", self)
        self.hide()

    def mostrar(self, texto: str):
        self.setText(texto); self.adjustSize()
        pai = self.parentWidget()
        self.move((pai.width() - self.width()) // 2, pai.height() - self.height() - 32)
        self.raise_(); self.show()
        self.anim.stop(); self.anim.setDuration(180); self.anim.setStartValue(0.0); self.anim.setEndValue(1.0)
        self.anim.start()
        QTimer.singleShot(1800, self._sumir)

    def _sumir(self):
        self.anim.stop(); self.anim.setDuration(300); self.anim.setStartValue(1.0); self.anim.setEndValue(0.0)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.finished.connect(self.hide)
        self.anim.start()


def definir_titulo(rot: QLabel, texto: str):
    """Títulos longos (comuns em chamados) ficam menores para não ocupar meia tela."""
    rot.setText(texto)
    tam = 20 if len(texto) <= 60 else (17 if len(texto) <= 110 else 15)
    rot.setStyleSheet(f"font-size: {tam}pt;")


def pagina_rolavel(conteudo: QWidget) -> QScrollArea:
    s = QScrollArea(); s.setWidgetResizable(True); s.setFrameShape(QFrame.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)   # nunca cortar conteúdo
    s.setWidget(conteudo)
    return s


def botao_excluir(sinal) -> QPushButton:
    b = botao("", "lixeira", "icone", 18)
    b.setToolTip("Excluir serviço")
    b.clicked.connect(sinal)
    return b


class Pagina(QWidget):
    """Base: conteúdo centralizado com largura máxima, para não esticar em telas largas.

    Com `rolavel=True` (padrão) a página inteira rola quando a janela fica pequena, em vez
    de espremer os cartões (um título longo em várias linhas comia o espaço do texto de abertura).
    """

    def __init__(self, rolavel: bool = True):
        super().__init__()
        self.setObjectName("pagina")
        raiz = QVBoxLayout(self); raiz.setContentsMargins(0, 0, 0, 0)
        miolo = QWidget(); miolo.setObjectName("pagina")
        externo = QHBoxLayout(miolo); externo.setContentsMargins(36, 28, 36, 28)
        self.corpo = QWidget(); self.corpo.setObjectName("pagina"); self.corpo.setMaximumWidth(920)
        self.v = QVBoxLayout(self.corpo); self.v.setContentsMargins(0, 0, 0, 0); self.v.setSpacing(16)
        externo.addStretch(); externo.addWidget(self.corpo, 100); externo.addStretch()
        raiz.addWidget(pagina_rolavel(miolo) if rolavel else miolo)

    def cabecalho(self, titulo: str, sub: str = "") -> tuple[QLabel, QLabel]:
        t = rotulo(titulo, "titulo", True); s = rotulo(sub, "subtitulo", True)
        self.v.addWidget(t)
        if sub is not None:
            self.v.addWidget(s)
        return t, s


# ====================================================================== páginas
class PaginaNovo(Pagina):
    criar = Signal(object, str, str, bool)   # (fontes [{tipo, origem, nome}], nome, solicitante, sugestões)

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.cabecalho("Novo serviço", "Escolha uma ou mais fontes: vídeo do computador, link de um vídeo, arquivo do chamado "
                       "ou documento Word/PDF. O programa prepara a abertura, a especificação e os testes.")
        c, cv = cartao(margem=24)
        seg = QFrame(); seg.setObjectName("segmentos")
        sh = QHBoxLayout(seg); sh.setContentsMargins(3, 3, 3, 3); sh.setSpacing(2)
        self.grupo = QButtonGroup(self)
        self.bt_arquivo = botao("Vídeo", "monitor", tam=15)
        self.bt_link = botao("Link da web", "link", tam=15)
        self.bt_chamado = botao("Chamado", "chamado", tam=15)
        self.bt_documento = botao("Word / PDF", "documento", tam=15)
        for i, b in enumerate((self.bt_arquivo, self.bt_link, self.bt_chamado, self.bt_documento)):
            b.setObjectName("segmento"); b.setCheckable(True)
            self.grupo.addButton(b, i); sh.addWidget(b)
        self.bt_arquivo.setChecked(True)
        lin = QHBoxLayout(); lin.addWidget(seg); lin.addStretch()
        cv.addLayout(lin)
        self.origens = QStackedWidget()
        self.area = AreaVideo(); self.area.escolhido.connect(self._escolher)
        self.link = PainelLink(cfg); self.link.verificado.connect(self._link_ok)
        self.area_chamado = AreaChamado(); self.area_chamado.escolhido.connect(self._escolher_chamado)
        self.area_documento = AreaDocumento(); self.area_documento.escolhido.connect(self._escolher_documento)
        self.origens.addWidget(self.area); self.origens.addWidget(self.link); self.origens.addWidget(self.area_chamado)
        self.origens.addWidget(self.area_documento)
        self.grupo.idClicked.connect(self.origens.setCurrentIndex)
        cv.addWidget(self.origens)
        # Só para chamado: deixar a IA sugerir pontos além do que está escrito
        self.op_sug = QFrame(); self.op_sug.setObjectName("cartao_suave")
        sv = QVBoxLayout(self.op_sug); sv.setContentsMargins(14, 10, 14, 10); sv.setSpacing(2)
        self.sugestoes = QCheckBox("Permitir que a IA sugira pontos pertinentes")
        self.sugestoes.setStyleSheet("font-weight:600; background:transparent")
        self.sugestoes.setChecked(bool(cfg.chamado_sugestoes))
        sv.addWidget(self.sugestoes)
        exp = rotulo("Desligado: a especificação fica fiel ao chamado ou documento, sem perguntas nem acréscimos.  "
                     "Ligado: a IA também pergunta sobre lacunas e sugere casos de exceção nos testes "
                     "(marcados como sugestão). A abertura escrita na fonte é usada nos dois casos.", "suave", True)
        exp.setContentsMargins(26, 0, 0, 0); exp.setStyleSheet("background:transparent")
        sv.addWidget(exp)
        self.op_sug.setVisible(False)
        self.grupo.idClicked.connect(self._atualizar_sugestoes)
        # Lista de fontes já adicionadas (serviço com várias fontes)
        self.fontes: list[dict] = []
        self.cartao_fontes, fl = cartao("cartao_suave", 14); fl.setSpacing(6)
        self.titulo_fontes = rotulo("", "titulo_cartao"); fl.addWidget(self.titulo_fontes)
        self.dica_fontes = rotulo("", "suave", True); fl.addWidget(self.dica_fontes)
        self.lista_fontes = QVBoxLayout(); self.lista_fontes.setSpacing(4); fl.addLayout(self.lista_fontes)
        fl.addWidget(rotulo("Chamado e documento definem o serviço; o vídeo complementa com explicação e telas. "
                            "Contradições entre as fontes viram perguntas.", "fraco", True))
        self.cartao_fontes.setVisible(False)
        cv.addWidget(self.cartao_fontes)
        cv.addWidget(self.op_sug)
        g = QGridLayout(); g.setHorizontalSpacing(16); g.setVerticalSpacing(6)
        g.addWidget(rotulo("Nome do serviço", "suave"), 0, 0)
        g.addWidget(rotulo("Solicitante", "suave"), 0, 1)
        self.nome = QLineEdit(); self.nome.setPlaceholderText("Ex.: Romaneio – Valor Frete obrigatório")
        self.solic = QLineEdit(); self.solic.setPlaceholderText("Quem pediu o serviço")
        g.addWidget(self.nome, 1, 0); g.addWidget(self.solic, 1, 1)
        g.setColumnStretch(0, 3); g.setColumnStretch(1, 2)
        cv.addSpacing(6); cv.addLayout(g)
        h = QHBoxLayout()
        self.bt_mais = botao("Adicionar outra fonte", "mais", tam=14)
        self.bt_mais.setToolTip("Guarda a fonte escolhida e deixa escolher mais uma (vídeo, link, chamado ou Word/PDF).")
        self.bt_mais.clicked.connect(self._adicionar_fonte)
        self.bt = botao("Iniciar", "play", "primario", 14)
        self.bt.clicked.connect(self._iniciar)
        h.addWidget(self.bt_mais); h.addStretch(); h.addWidget(self.bt); cv.addSpacing(6); cv.addLayout(h)
        self.v.addWidget(c)

        dica, dv = cartao("cartao_suave", 18)
        cab = QHBoxLayout(); ic = QLabel(); ICONES.aplicar(ic, "ideia", "destaque", 18)
        self.dica_titulo = rotulo("", "titulo_cartao")
        cab.addWidget(ic); cab.addWidget(self.dica_titulo); cab.addStretch()
        dv.addLayout(cab)
        self.dica_texto = rotulo("", "suave", True)
        dv.addWidget(self.dica_texto)
        self.grupo.idClicked.connect(self._dicas)
        self._dicas(0)
        self.v.addWidget(dica)
        self.v.addStretch()

    def _escolher(self, arq: str):
        if not Path(arq).is_file():
            return
        tmp = Path(tempfile.gettempdir()) / "GeradorServicosTID" / "miniatura.png"
        tmp.parent.mkdir(exist_ok=True)
        try:
            dur = video.duracao(self.cfg.ffmpeg(), Path(arq))
        except Exception:
            dur = None
        self.area.mostrar(arq, video.miniatura(self.cfg.ffmpeg(), Path(arq), tmp), dur)
        if not self.nome.text():
            self.nome.setText(Path(arq).stem)
            self.nome.setCursorPosition(0)

    DICAS = {
        0: ("Dicas para um bom vídeo",
            "•  Fale o caminho dos menus enquanto navega e diga o nome do campo ou botão envolvido.\n"
            "•  Explique como funciona hoje, como deve ficar e as exceções que conhecer.\n"
            "•  Grave em boa resolução, com a janela do sistema bem visível."),
        1: ("Dicas para usar um link",
            "•  O link precisa abrir o vídeo sem login.\n"
            "•  Clique em Verificar para conferir título e duração antes de iniciar.\n"
            "•  Na TID Mídia, use \"Copiar endereço do vídeo\" (botão direito sobre o vídeo)."),
        2: ("Sobre o arquivo do chamado",
            "•  Use o arquivo .txt exportado do sistema de chamados, sem alterar o conteúdo.\n"
            "•  O programa lê todas as mensagens, os comentários internos e as imagens anexadas.\n"
            "•  O que foi combinado com o cliente no chamado vira decisão registrada no documento."),
        3: ("Sobre o documento Word ou PDF",
            "•  Use um documento que já descreva as alterações (Word .docx ou PDF; .doc antigo: salve como .docx).\n"
            "•  O programa lê o texto na ordem e aproveita as imagens do documento como figuras.\n"
            "•  PDF escaneado (sem texto) também funciona: as páginas são lidas como imagens."),
    }

    def _dicas(self, i: int):
        t, txt = self.DICAS[i]
        self.dica_titulo.setText(t); self.dica_texto.setText(txt)

    def _escolher_chamado(self, arq: str):
        if not Path(arq).is_file():
            return
        try:
            dados = chamado.extrair(Path(arq), None)
        except chamado.ErroChamado as e:
            self.area_chamado.mostrar_chamado(arq, None, str(e)); return
        except Exception as e:
            self.area_chamado.mostrar_chamado(arq, None, f"Não foi possível ler o arquivo: {e}"); return
        self.area_chamado.mostrar_chamado(arq, dados)
        c = dados["campos"]
        if not self.nome.text().strip():
            base = f"Chamado {dados['numero']}" if dados["numero"] else "Chamado"
            nome = f"{base} – {c['proposito']}" if c.get("proposito") else base
            if len(nome) > 90:                       # corta na última palavra inteira
                nome = nome[:90].rsplit(" ", 1)[0].rstrip(" ,;–-") + "…"
            self.nome.setText(nome)
            self.nome.setCursorPosition(0)
        if not self.solic.text().strip() and c.get("solicitante"):
            self.solic.setText(c["solicitante"])

    def _escolher_documento(self, arq: str):
        if not Path(arq).is_file():
            return
        try:
            dados = fonte_documento.extrair(Path(arq), None)
        except fonte_documento.ErroDocumento as e:
            self.area_documento.mostrar_documento(arq, None, str(e)); return
        except Exception as e:
            self.area_documento.mostrar_documento(arq, None, f"Não foi possível ler o arquivo: {e}"); return
        self.area_documento.mostrar_documento(arq, dados)
        c = dados["campos"]
        if not self.nome.text().strip():
            nome = c.get("proposito") or dados.get("titulo") or Path(arq).stem
            if len(nome) > 90:
                nome = nome[:90].rsplit(" ", 1)[0].rstrip(" ,;–-") + "…"
            self.nome.setText(nome); self.nome.setCursorPosition(0)
        if not self.solic.text().strip() and c.get("solicitante"):
            self.solic.setText(c["solicitante"])

    def _link_ok(self, info: dict):
        if not self.nome.text().strip() and info.get("titulo"):
            self.nome.setText(info["titulo"][:80])

    ROTULO_FONTE = {"video": ("Vídeo", "monitor"), "link": ("Link de vídeo", "link"),
                    "chamado": ("Chamado", "chamado"), "documento": ("Documento", "documento")}

    def _fonte_atual(self, avisar: bool = True) -> dict | None:
        """A fonte escolhida na aba atual, ou None (com aviso, se pedido)."""
        atual = self.origens.currentWidget()
        if atual is self.area_chamado:
            tipo, origem, ok, msg = "chamado", self.area_chamado.caminho, None, "Escolha um arquivo de chamado válido."
        elif atual is self.area_documento:
            tipo, origem, ok, msg = "documento", self.area_documento.caminho, None, \
                "Escolha um documento Word (.docx) ou PDF válido."
        elif atual is self.link:
            origem = self.link.url.text().strip()
            tipo, ok, msg = "link", download.link_valido(origem), "Informe o link completo do vídeo, começando com https://"
        else:
            tipo, origem, ok, msg = "video", self.area.caminho, None, "Escolha o vídeo do serviço."
        if ok is None:
            ok = bool(origem) and Path(origem).is_file()
        if not ok:
            if avisar:
                QMessageBox.warning(self, "Fonte", msg)
            return None
        return {"tipo": tipo, "origem": origem, "nome": origem if tipo == "link" else Path(origem).name}

    def _limpar_aba_atual(self):
        atual = self.origens.currentWidget()
        (self.area_chamado if atual is self.area_chamado else self.area_documento if atual is self.area_documento
         else self.link if atual is self.link else self.area).limpar()

    def _adicionar_fonte(self):
        f = self._fonte_atual()
        if not f:
            return
        if any(x["tipo"] == f["tipo"] and x["origem"] == f["origem"] for x in self.fontes):
            QMessageBox.information(self, "Fonte", "Essa fonte já está na lista.")
            return
        self.fontes.append(f)
        self._limpar_aba_atual()
        self._atualizar_fontes()

    def _remover_fonte(self, i: int):
        del self.fontes[i]
        self._atualizar_fontes()

    def _atualizar_fontes(self):
        while self.lista_fontes.count():
            w = self.lista_fontes.takeAt(0).widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        for i, f in enumerate(self.fontes):
            linha = QWidget(); linha.setStyleSheet("background:transparent")
            h = QHBoxLayout(linha); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
            rot, ic_nome = self.ROTULO_FONTE[f["tipo"]]
            ic = QLabel(); ICONES.aplicar(ic, ic_nome, "destaque", 16); h.addWidget(ic)
            t = rotulo(f"<b>{i + 1}. {rot}</b>  —  {__import__('html').escape(f['nome'])}"); t.setWordWrap(True)
            h.addWidget(t, 1)
            b = botao("", "lixeira", "icone", 15); b.setToolTip("Tirar da lista")
            b.clicked.connect(lambda _=False, i=i: self._remover_fonte(i)); h.addWidget(b)
            self.lista_fontes.addWidget(linha)
        n = len(self.fontes)
        self.cartao_fontes.setVisible(n > 0)
        self.titulo_fontes.setText(f"Fontes deste serviço ({n})")
        self.dica_fontes.setText("Escolha a próxima fonte acima e clique em \"Adicionar outra fonte\", ou clique em "
                                 "Iniciar: a fonte que estiver escolhida acima também entra no serviço.")
        self._atualizar_sugestoes()

    def _atualizar_sugestoes(self, *_):
        definicao = any(f["tipo"] in ("chamado", "documento") for f in self.fontes)
        self.op_sug.setVisible(self.origens.currentIndex() in (2, 3) or definicao)

    def _iniciar(self):
        fontes = list(self.fontes)
        atual = self._fonte_atual(avisar=not fontes)
        if atual and not any(x["tipo"] == atual["tipo"] and x["origem"] == atual["origem"] for x in fontes):
            fontes.append(atual)
        if not fontes:
            return
        if not self.nome.text().strip():
            QMessageBox.warning(self, "Nome", "Informe um nome para o serviço.")
            self.nome.setFocus()
            return
        definicao = any(f["tipo"] in ("chamado", "documento") for f in fontes)
        self.criar.emit(fontes, self.nome.text().strip(), self.solic.text().strip(),
                        definicao and self.sugestoes.isChecked())

    def limpar(self):
        self.area.limpar(); self.link.limpar(); self.area_chamado.limpar(); self.area_documento.limpar()
        self.nome.clear(); self.solic.clear()
        self.fontes = []; self._atualizar_fontes()
        self.bt_arquivo.setChecked(True); self.origens.setCurrentIndex(0); self._dicas(0)
        self.op_sug.setVisible(False); self.sugestoes.setChecked(bool(self.cfg.chamado_sugestoes))


class PaginaProjeto(Pagina):
    continuar = Signal()
    pausar = Signal()
    refazer = Signal(str)
    abrir_pasta = Signal()
    excluir = Signal()

    def __init__(self):
        super().__init__()
        cab = QHBoxLayout()
        self.titulo = rotulo("", "titulo", True); cab.addWidget(self.titulo, 1)
        self.bt_excluir = botao_excluir(self.excluir); cab.addWidget(self.bt_excluir, 0, Qt.AlignVCenter)
        self.v.addLayout(cab)
        self.sub = rotulo("", "subtitulo", True); self.v.addWidget(self.sub)
        c, cv = cartao(margem=24)
        topo = QHBoxLayout()
        topo.addWidget(rotulo("Progresso", "titulo_cartao")); topo.addStretch()
        self.chip = chip("", "neutro"); topo.addWidget(self.chip)
        cv.addLayout(topo)
        self.etapas = Etapas(); cv.addWidget(self.etapas)

        self.erro, ev = cartao("aviso_erro", 14)
        eh = QHBoxLayout(); ic = QLabel(); ICONES.aplicar(ic, "alerta", "erro", 18)
        eh.addWidget(ic, 0, Qt.AlignTop); self.erro_txt = rotulo("", quebra=True)
        self.erro_txt.setTextInteractionFlags(Qt.TextSelectableByMouse)
        eh.addWidget(self.erro_txt, 1); ev.addLayout(eh)
        cv.addWidget(self.erro)

        self.msg = rotulo("", "suave", True); cv.addWidget(self.msg)
        self.barra = QProgressBar(); self.barra.setTextVisible(False); cv.addWidget(self.barra)
        h = QHBoxLayout(); h.setSpacing(8)
        self.bt_cont = botao("Continuar", "play", "primario", 14); self.bt_cont.clicked.connect(self.continuar)
        self.bt_pausa = botao("Pausar", "pausa", tam=14); self.bt_pausa.clicked.connect(self.pausar)
        self.bt_pasta = botao("Abrir pasta", "pasta", "fantasma"); self.bt_pasta.clicked.connect(self.abrir_pasta)
        for w in (self.bt_cont, self.bt_pausa, self.bt_pasta):
            h.addWidget(w)
        h.addStretch()
        self.refazer_cb = QComboBox()
        for chave, rot in ETAPAS[1:]:
            self.refazer_cb.addItem(rot, chave)
        self.bt_refazer = botao("Refazer a partir de", "refazer", "fantasma")
        self.bt_refazer.clicked.connect(lambda: self.refazer.emit(self.refazer_cb.currentData()))
        cv.addSpacing(4); cv.addLayout(h)
        h2 = QHBoxLayout(); h2.setSpacing(8)
        h2.addStretch(); h2.addWidget(self.bt_refazer); h2.addWidget(self.refazer_cb)
        cv.addLayout(h2)
        self.v.addWidget(c)
        self.v.addStretch()

    def mostrar(self, p: Projeto, rodando: bool):
        definir_titulo(self.titulo, p.nome)
        partes = [f"Solicitante: {p.dados.get('solicitante') or 'não informado'}"]
        if p.origem_url:
            from urllib.parse import urlparse
            partes.append(f"Vídeo via link ({urlparse(p.origem_url).netloc})")
        if p.tipo == "chamado":
            partes.append(f"Fonte: arquivo do chamado ({p.chamado.name})")
        if p.tipo == "documento":
            partes.append(f"Fonte: documento ({p.documento_fonte.name})")
        if p.tipo == "multiplo":
            from .multiplas import ROTULOS
            partes.append("Fontes: " + ", ".join(ROTULOS[f["tipo"]] for f in p.fontes))
        if p.dados.get("refazer"):
            r = p.dados["refazer"]
            partes.append(f"Refazendo ({Projeto.MODOS.get(r['modo'], r['modo']).lower()}): {r['instrucoes'][:60]}")
        if p.tipo in ("chamado", "documento") or any(f["tipo"] in ("chamado", "documento") for f in p.fontes):
            fiel = {"chamado": "ao chamado", "documento": "ao documento"}.get(p.tipo, "às fontes")
            partes.append("Sugestões da IA: " + ("ligadas" if p.sugestoes_ia else f"desligadas (fiel {fiel})"))
        try:
            partes.append("Criado em " + datetime.fromisoformat(p.dados["criado_em"]).strftime("%d/%m/%Y %H:%M"))
        except (KeyError, ValueError):
            pass
        self.sub.setText("   •   ".join(partes))
        prox = p.proxima_etapa()
        erro = p.dados.get("erro")
        estados = []
        self.refazer_cb.clear()
        for chave, _ in ETAPAS[1:]:
            self.refazer_cb.addItem(p.rotulo(chave), chave)
        for chave, _ in ETAPAS:
            rot = p.rotulo(chave)
            if p.concluida(chave):
                estados.append((rot, "feito"))
            elif erro and erro["etapa"] == chave and not rodando:
                estados.append((rot, "erro"))
            elif chave == prox:
                estados.append((rot, "atual"))
            else:
                estados.append((rot, "pendente"))
        self.etapas.definir(estados, rodando)
        txt, tom = ("Processando", "andamento") if rodando else status_projeto(p)
        self.chip.setText(txt); self.chip.setProperty("tom", tom)
        self.chip.style().unpolish(self.chip); self.chip.style().polish(self.chip)
        self.erro.setVisible(bool(erro) and not rodando)
        if erro:
            self.erro_txt.setText(f"<b>Parou com erro:</b> {erro['mensagem']}<br>"
                                  "Corrija o problema e clique em Continuar: o que já foi feito não será refeito.")
        if not rodando:
            self.msg.setText("" if erro else ("Progresso salvo. Clique em Continuar para seguir de onde parou."
                                               if prox else "Serviço concluído."))
            self.barra.setVisible(False)
        self.bt_cont.setEnabled(not rodando and prox is not None)
        self.bt_pausa.setEnabled(rodando)
        self.bt_refazer.setEnabled(not rodando); self.refazer_cb.setEnabled(not rodando)
        self.bt_excluir.setEnabled(not rodando)

    def progresso(self, msg: str, frac: float):
        self.msg.setText(msg)
        self.barra.setVisible(True)
        if frac < 0:
            self.barra.setRange(0, 0)
        else:
            self.barra.setRange(0, 100); self.barra.setValue(int(frac * 100))


class PaginaPerguntas(Pagina):
    salvar = Signal(dict, bool)
    excluir = Signal()

    def __init__(self):
        super().__init__(rolavel=False)       # já tem a lista de perguntas rolável e os botões fixos embaixo
        cab = QHBoxLayout()
        t = rotulo("Perguntas antes de gerar", "titulo"); cab.addWidget(t); cab.addStretch()
        self.contador = chip("", "neutro"); cab.addWidget(self.contador, 0, Qt.AlignVCenter)
        cab.addWidget(botao_excluir(self.excluir), 0, Qt.AlignVCenter)
        self.v.addLayout(cab)
        self.v.addWidget(rotulo("O vídeo deixou estes pontos em aberto. Responda ou use a sugestão, para que a "
                                "especificação e os testes fiquem completos. Você pode salvar e continuar depois.",
                                "subtitulo", True))
        self.lista = QWidget(); self.lista.setObjectName("pagina")
        self.lv = QVBoxLayout(self.lista); self.lv.setContentsMargins(0, 0, 8, 0); self.lv.setSpacing(12)
        self.v.addWidget(pagina_rolavel(self.lista), 1)
        h = QHBoxLayout()
        b1 = botao("Salvar e continuar depois", "salvar", tam=15); b1.clicked.connect(lambda: self._salvar(False))
        b2 = botao("Gerar documentação", "seta", "primario", 15, icone_depois=True)
        b2.clicked.connect(lambda: self._salvar(True))
        h.addStretch(); h.addWidget(b1); h.addWidget(b2)
        self.v.addLayout(h)
        self.campos: dict[str, QPlainTextEdit] = {}

    def mostrar(self, perguntas: list[dict], respostas: dict):
        while self.lv.count():
            w = self.lv.takeAt(0).widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        self.campos = {}
        for q in perguntas:
            c, cv = cartao(margem=18)
            topo = QHBoxLayout(); topo.setSpacing(10)
            topo.addWidget(chip(q["id"], "andamento"), 0, Qt.AlignTop)
            topo.addWidget(rotulo(f"<b>{q['pergunta']}</b>", quebra=True), 1)
            cv.addLayout(topo)
            cv.addWidget(rotulo(q["motivo"], "suave", True))
            ed = QPlainTextEdit(respostas.get(q["id"], "")); ed.setFixedHeight(64)
            ed.setPlaceholderText("Digite a resposta…")
            ed.textChanged.connect(self._contar)
            cv.addWidget(ed)
            sug = QHBoxLayout(); sug.setSpacing(6)
            ic = QLabel(); ICONES.aplicar(ic, "ideia", "suave", 15); ic.setContentsMargins(0, 1, 0, 0)
            sug.addWidget(ic, 0, Qt.AlignTop)
            sug.addWidget(rotulo(f"Sugestão: {q['sugestao']}", "fraco", True), 1)
            bs = botao("Usar sugestão", None, "fantasma")
            bs.clicked.connect(lambda _=False, e=ed, s=q["sugestao"]: e.setPlainText(s))
            sug.addWidget(bs, 0, Qt.AlignTop)
            cv.addLayout(sug)
            self.lv.addWidget(c)
            self.campos[q["id"]] = ed
        self.lv.addStretch()
        self._contar()

    def _contar(self):
        n = sum(1 for e in self.campos.values() if e.toPlainText().strip())
        tot = len(self.campos)
        self.contador.setText(f"{n} de {tot} respondidas")
        self.contador.setProperty("tom", "ok" if n == tot else "neutro")
        self.contador.style().unpolish(self.contador); self.contador.style().polish(self.contador)

    def _salvar(self, finalizar: bool):
        resp = {k: e.toPlainText().strip() for k, e in self.campos.items()}
        if finalizar and any(not r for r in resp.values()):
            if QMessageBox.question(self, "Perguntas sem resposta",
                                    "Há perguntas sem resposta. Nelas será mantida a sugestão. Continuar?") != QMessageBox.Yes:
                return
        self.salvar.emit(resp, finalizar)


class PaginaResultado(Pagina):
    refazer = Signal(str)
    refazer_analise = Signal()
    abrir_versao = Signal(int)
    usar_versao = Signal(int)
    copiado = Signal()
    abrir_doc = Signal()
    abrir_pasta = Signal()
    excluir = Signal()
    gerar_word = Signal()

    def __init__(self):
        super().__init__()
        cab = QHBoxLayout()
        self.titulo = rotulo("", "titulo", True); cab.addWidget(self.titulo, 1)
        self.chip_versao = chip("", "neutro"); cab.addWidget(self.chip_versao, 0, Qt.AlignVCenter)
        cab.addWidget(chip("Concluído", "ok"), 0, Qt.AlignVCenter)
        cab.addWidget(botao_excluir(self.excluir), 0, Qt.AlignVCenter)
        self.v.addLayout(cab)
        self.sub = rotulo("", "subtitulo", True); self.v.addWidget(self.sub)

        self.mudou, mv = cartao("cartao_suave", 16)
        mh = QHBoxLayout(); ic = QLabel(); ICONES.aplicar(ic, "refazer", "destaque", 18)
        mh.addWidget(ic, 0, Qt.AlignTop)
        self.mudou_titulo = rotulo("", "titulo_cartao"); mh.addWidget(self.mudou_titulo, 1)
        mv.addLayout(mh)
        self.mudou_texto = rotulo("", quebra=True); self.mudou_texto.setTextFormat(Qt.PlainText)
        self.mudou_texto.setTextInteractionFlags(Qt.TextSelectableByMouse); mv.addWidget(self.mudou_texto)
        self.mudou_instr = rotulo("", "suave", True); self.mudou_instr.setTextFormat(Qt.PlainText)
        mv.addWidget(self.mudou_instr)
        self.v.addWidget(self.mudou)

        c, cv = cartao(margem=22)
        h = QHBoxLayout()
        tv = QVBoxLayout(); tv.setSpacing(2)
        tv.addWidget(rotulo("Texto de abertura", "titulo_cartao"))
        tv.addWidget(rotulo("Cole no campo \"Solicitante\" da aba Descrição. Pode ajustar antes de copiar.", "suave", True))
        h.addLayout(tv, 1)
        self.bt_copiar = botao("Copiar", "copiar", "primario", 15); self.bt_copiar.clicked.connect(self._copiar)
        h.addWidget(self.bt_copiar, 0, Qt.AlignTop)
        cv.addLayout(h)
        self.texto = QPlainTextEdit(); self.texto.setObjectName("leitura"); self.texto.setMinimumHeight(210)
        cv.addWidget(self.texto)
        self.v.addWidget(c)

        c, cv = cartao(margem=22)
        h = QHBoxLayout(); h.setSpacing(12)
        ic = QLabel(); ICONES.aplicar(ic, "documento", "destaque", 28); h.addWidget(ic, 0, Qt.AlignTop)
        tv = QVBoxLayout(); tv.setSpacing(2)
        tv.addWidget(rotulo("Especificação (Word)", "titulo_cartao"))
        self.nome_doc = rotulo("", "suave", True); tv.addWidget(self.nome_doc)
        h.addLayout(tv, 1)
        acoes = QVBoxLayout(); acoes.setSpacing(0)
        b = botao("Gerar Word…", "documento", "fantasma"); b.clicked.connect(self.gerar_word)
        b.setToolTip("Gera o Word completo ou só as partes de um modelo (Solicitações, Testes…), sem chamar a IA.")
        acoes.addWidget(b, 0, Qt.AlignRight)
        self.bt_perg = botao("Revisar respostas", "salvar", "fantasma")
        self.bt_perg.clicked.connect(lambda: self.refazer.emit("respondido"))
        acoes.addWidget(self.bt_perg, 0, Qt.AlignRight)
        h.addLayout(acoes)
        cv.addLayout(h)
        g = QHBoxLayout(); g.setSpacing(12)
        self.numeros = {}
        for chave, rot in (("regras", "Regras de negócio"), ("criterios", "Critérios de aceite"),
                           ("casos_teste", "Casos de teste")):
            f, fv = cartao("cartao_suave", 14); fv.setSpacing(0)
            n = rotulo("0", "numero"); fv.addWidget(n); fv.addWidget(rotulo(rot, "suave"))
            self.numeros[chave] = n
            g.addWidget(f)
        cv.addLayout(g)
        h = QHBoxLayout(); h.setSpacing(8)
        b = botao("Abrir documento", "documento", "primario", 15); b.clicked.connect(self.abrir_doc); h.addWidget(b)
        b = botao("Abrir pasta", "pasta", tam=15); b.clicked.connect(self.abrir_pasta); h.addWidget(b)
        h.addStretch()
        b = botao("Refazer análise…", "refazer", tam=15); b.clicked.connect(self.refazer_analise); h.addWidget(b)
        b.setToolTip("Passe instruções à IA para ajustar ou refazer a análise. A versão atual fica guardada.")
        cv.addSpacing(4); cv.addLayout(h)
        self.v.addWidget(c)

        self.cartao_versoes, vv = cartao(margem=22)
        vv.addWidget(rotulo("Versões", "titulo_cartao"))
        vv.addWidget(rotulo("Cada refação gera uma nova versão. Você pode abrir ou voltar a usar qualquer uma.",
                            "suave", True))
        self.lista_versoes = QVBoxLayout(); self.lista_versoes.setSpacing(6)
        vv.addLayout(self.lista_versoes)
        self.v.addWidget(self.cartao_versoes)
        self.v.addStretch()
        self.projeto = None

    def _mostrar_versoes(self, p: Projeto):
        while self.lista_versoes.count():
            w = self.lista_versoes.takeAt(0).widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        for v in reversed(p.versoes):
            f, fv = cartao("cartao_suave", 12); fv.setSpacing(2)
            h = QHBoxLayout(); h.setSpacing(8)
            try:
                quando = datetime.fromisoformat(v["criado_em"]).strftime("%d/%m/%Y %H:%M")
            except (KeyError, ValueError):
                quando = ""
            t = rotulo(f"<b>v{v['n']}</b>  ·  {Projeto.MODOS.get(v['modo'], v['modo'])}  ·  {quando}")
            t.setStyleSheet("background:transparent"); h.addWidget(t, 1)
            if v["n"] == p.versao_atual:
                h.addWidget(chip("atual", "ok"), 0, Qt.AlignVCenter)
            else:
                bu = botao("Usar esta versão", None, "fantasma"); bu.clicked.connect(lambda _=False, n=v["n"]: self.usar_versao.emit(n))
                h.addWidget(bu)
            ba = botao("Abrir", "documento", "fantasma"); ba.clicked.connect(lambda _=False, n=v["n"]: self.abrir_versao.emit(n))
            h.addWidget(ba)
            fv.addLayout(h)
            if v.get("instrucoes"):
                i = rotulo("Instruções: " + v["instrucoes"], "suave", True); i.setTextFormat(Qt.PlainText)
                i.setStyleSheet("background:transparent"); fv.addWidget(i)
            self.lista_versoes.addWidget(f)

    def mostrar(self, p: Projeto):
        self.projeto = p
        an = p.ler_json("ia/analise_final.json")
        definir_titulo(self.titulo, an["titulo"])
        self.sub.setText(f"{an['modulo']}  •  {an['rotina']}")
        arq = p.pasta / "saida" / "abertura.txt"
        self.texto.setPlainText(arq.read_text(encoding="utf-8") if arq.exists() else texto_abertura(an["abertura"]))
        self.nome_doc.setText((p.pasta / p.dados.get("documento", "")).name)
        for chave, n in self.numeros.items():
            n.setText(str(len(an.get(chave, []))))
        self.bt_perg.setVisible(bool((p.ler_json("ia/analise_inicial.json") or {}).get("perguntas")))
        atual = next((v for v in p.versoes if v["n"] == p.versao_atual), None)
        self.chip_versao.setVisible(bool(atual))
        if atual:
            self.chip_versao.setText(f"Versão {atual['n']}")
        refeita = bool(atual and atual["modo"] in ("ajuste", "zero"))
        self.mudou.setVisible(refeita)
        if refeita:
            self.mudou_titulo.setText(f"O que mudou na versão {atual['n']} "
                                      f"({Projeto.MODOS[atual['modo']].lower()})")
            self.mudou_texto.setText(atual.get("resumo") or "A IA não informou o resumo das mudanças.")
            self.mudou_instr.setText("Instruções: " + atual.get("instrucoes", ""))
        self.cartao_versoes.setVisible(len(p.versoes) >= 2)
        self._mostrar_versoes(p)

    def _copiar(self):
        QGuiApplication.clipboard().setText(self.texto.toPlainText())
        if self.projeto:
            (self.projeto.pasta / "saida" / "abertura.txt").write_text(self.texto.toPlainText(), encoding="utf-8")
        self.copiado.emit()


class PaginaVazia(Pagina):
    novo = Signal()

    def __init__(self):
        super().__init__()
        self.v.addStretch()
        ic = QLabel(); ic.setAlignment(Qt.AlignCenter); ICONES.aplicar(ic, "video", "suave", 48)
        self.v.addWidget(ic)
        t = rotulo("Nenhum serviço selecionado", "titulo_cartao"); t.setAlignment(Qt.AlignCenter); self.v.addWidget(t)
        s = rotulo("Escolha um serviço na lista ou comece um novo a partir de um vídeo, de um link, de um chamado ou de um documento.", "suave"); s.setAlignment(Qt.AlignCenter)
        self.v.addWidget(s)
        h = QHBoxLayout(); b = botao("Novo serviço", "mais", "primario", 15); b.clicked.connect(self.novo)
        h.addStretch(); h.addWidget(b); h.addStretch(); self.v.addLayout(h)
        self.v.addStretch()


# ====================================================================== configurações
class OpcaoIA(QFrame):
    """Cartão de uma opção de IA: botão de rádio, título, explicação e campos próprios."""

    def __init__(self, titulo: str, texto: str):
        super().__init__()
        self.setObjectName("opcao")
        v = QVBoxLayout(self); v.setContentsMargins(16, 14, 16, 14); v.setSpacing(6)
        self.radio = QRadioButton(titulo)
        self.radio.setStyleSheet("font-weight:600; font-size:10.5pt; background:transparent")
        v.addWidget(self.radio)
        self.texto = rotulo(texto, "suave", True); self.texto.setContentsMargins(26, 0, 0, 0)
        self.texto.setStyleSheet("background:transparent")
        v.addWidget(self.texto)
        self.campos = QWidget(); self.campos.setStyleSheet("background:transparent")
        self.cv = QVBoxLayout(self.campos); self.cv.setContentsMargins(26, 6, 0, 0); self.cv.setSpacing(6)
        v.addWidget(self.campos)
        self.radio.toggled.connect(self._marcar)
        self._marcar(False)

    def campo(self, rotulo_txt: str, w: QWidget):
        self.cv.addWidget(rotulo(rotulo_txt, "suave"))
        self.cv.addWidget(w)

    def _marcar(self, sim: bool):
        self.setProperty("sel", "true" if sim else "false")
        self.style().unpolish(self); self.style().polish(self)
        self.campos.setEnabled(sim)

    def mousePressEvent(self, e):
        self.radio.setChecked(True)
        super().mousePressEvent(e)


class DialogoConfig(QDialog):
    def __init__(self, cfg: Config, pai=None):
        from . import segredo
        super().__init__(pai)
        self.cfg = cfg
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(640)
        self.resize(680, 760)
        raiz = QVBoxLayout(self); raiz.setContentsMargins(0, 0, 0, 0)
        conteudo = QWidget(); conteudo.setObjectName("dialogo")
        v = QVBoxLayout(conteudo); v.setContentsMargins(28, 24, 28, 12); v.setSpacing(10)

        # ---------------------------------------------------------- IA
        v.addWidget(rotulo("Inteligência artificial", "titulo_cartao"))
        v.addWidget(rotulo("A especificação é redigida pela IA Claude, da Anthropic. Só o texto da transcrição "
                           "(ou do chamado) e as telas capturadas são enviados; o vídeo e o áudio nunca saem "
                           "do computador.", "suave", True))
        local = cfg.claude()
        self.op_local = OpcaoIA("Minha conta Claude (sem custo por serviço)",
                                "Usa o Claude Code deste computador com o login da sua assinatura. "
                                + (f"Encontrado em: {local}" if local else "Claude Code não encontrado neste computador."))
        self.claude = QLineEdit(cfg.caminho_claude)
        self.claude.setPlaceholderText("automático (deixe em branco)")
        bcp = botao("", "pasta", tam=16); bcp.clicked.connect(self._escolher_claude)
        h = QHBoxLayout(); h.addWidget(self.claude); h.addWidget(bcp)
        w = QWidget(); w.setLayout(h); h.setContentsMargins(0, 0, 0, 0)
        self.op_local.campo("Executável do Claude Code (opcional)", w)

        self.op_api = OpcaoIA("Chave de API da Anthropic (cobrança por uso)",
                              "Para computadores sem o Claude Code. Crie a chave em console.anthropic.com; "
                              "ela fica salva criptografada neste computador.\n"
                              "Econômico: cerca de US$ 0,02 por serviço  •  Máxima qualidade: cerca de US$ 0,50 a 1,00.")
        self.api_chave = QLineEdit(); self.api_chave.setEchoMode(QLineEdit.Password)
        self.api_chave.setPlaceholderText("Chave já configurada (deixe em branco para manter)"
                                          if segredo.decifrar(cfg.api_chave) else "sk-ant-…")
        self.op_api.campo("Chave", self.api_chave)
        seg = QFrame(); seg.setObjectName("segmentos")
        sh = QHBoxLayout(seg); sh.setContentsMargins(3, 3, 3, 3); sh.setSpacing(2)
        self.grupo_qual = QButtonGroup(self)
        self.bt_eco = botao("Econômico (Haiku)"); self.bt_max = botao("Máxima qualidade (Opus)")
        for i, b in enumerate((self.bt_eco, self.bt_max)):
            b.setObjectName("segmento"); b.setCheckable(True); self.grupo_qual.addButton(b, i); sh.addWidget(b)
        (self.bt_eco if cfg.api_qualidade == "economico" else self.bt_max).setChecked(True)
        lin = QHBoxLayout(); lin.setContentsMargins(0, 0, 0, 0); lin.addWidget(seg); lin.addStretch()
        w = QWidget(); w.setLayout(lin)
        self.op_api.campo("Qualidade", w)

        self.op_foundry = OpcaoIA("Azure · Claude no Microsoft Foundry (conta da empresa)",
                                  "Usa os modelos Claude implantados no Microsoft Foundry, com a cobrança na "
                                  "assinatura Azure da empresa. Os dados estão no portal do Foundry, na implantação "
                                  "do modelo (Endpoint, Key e nome da implantação).")
        self.f_endpoint = QLineEdit(cfg.foundry_endpoint)
        self.f_endpoint.setPlaceholderText("https://meu-recurso.services.ai.azure.com/anthropic/v1/messages  ou  meu-recurso")
        self.op_foundry.campo("Endereço (Endpoint) ou nome do recurso", self.f_endpoint)
        self.f_chave = QLineEdit(); self.f_chave.setEchoMode(QLineEdit.Password)
        self.f_chave.setPlaceholderText("Chave já configurada (deixe em branco para manter)"
                                        if segredo.decifrar(cfg.foundry_chave) else "Key do portal do Foundry")
        self.op_foundry.campo("Chave (Key)", self.f_chave)
        self.f_impl = QLineEdit(cfg.foundry_implantacao); self.f_impl.setPlaceholderText("ex.: claude-opus-5-5")
        self.op_foundry.campo("Nome da implantação (deployment)", self.f_impl)

        self.grupo_ia = QButtonGroup(self)
        for op, chave in ((self.op_local, "claude_local"), (self.op_api, "claude_api"), (self.op_foundry, "foundry")):
            self.grupo_ia.addButton(op.radio); op.radio.setProperty("chave", chave)
            v.addWidget(op)
            if cfg.provedor_ia == chave:
                op.radio.setChecked(True)
        if not self.grupo_ia.checkedButton():
            self.op_local.radio.setChecked(True)
        h = QHBoxLayout(); h.addStretch()
        bt = botao("Testar conexão", "play", tam=14); bt.clicked.connect(self._testar); h.addWidget(bt)
        v.addLayout(h)

        # ---------------------------------------------------------- geral
        v.addSpacing(8)
        v.addWidget(rotulo("Geral", "titulo_cartao"))
        f = QFormLayout(); f.setVerticalSpacing(10); f.setHorizontalSpacing(16)
        self.tema = QComboBox(); self.tema.addItem("Claro", "claro"); self.tema.addItem("Escuro", "escuro")
        self.tema.setCurrentIndex(max(0, self.tema.findData(cfg.tema)))
        f.addRow("Tema:", self.tema)
        self.pasta = QLineEdit(cfg.pasta_projetos)
        bp = botao("", "pasta", tam=16); bp.clicked.connect(self._escolher_pasta)
        h = QHBoxLayout(); h.addWidget(self.pasta); h.addWidget(bp)
        f.addRow("Pasta dos serviços:", h)
        self.whisper = QComboBox()
        for m, d in (("base", "base – mais rápido"), ("small", "small – equilibrado (recomendado)"),
                     ("medium", "medium – mais preciso, mais lento"), ("large-v3", "large-v3 – máxima precisão")):
            self.whisper.addItem(d, m)
        self.whisper.setCurrentIndex(max(0, self.whisper.findData(cfg.modelo_whisper)))
        f.addRow("Transcrição (Whisper):", self.whisper)
        self.timeout = QSpinBox(); self.timeout.setRange(5, 120); self.timeout.setValue(cfg.timeout_ia_min)
        self.timeout.setSuffix(" min")
        self.timeout.setButtonSymbols(QSpinBox.NoButtons)   # digita ou usa a rolagem do mouse
        f.addRow("Tempo máximo da IA:", self.timeout)
        self.ffmpeg = QLineEdit(cfg.caminho_ffmpeg); self.ffmpeg.setPlaceholderText("automático")
        f.addRow("Executável do ffmpeg:", self.ffmpeg)
        v.addLayout(f)

        # ---------------------------------------------------------- documento
        v.addSpacing(8)
        v.addWidget(rotulo("Documento Word", "titulo_cartao"))
        v.addWidget(rotulo("Cada modelo escolhe as seções do Word. O modelo padrão é aplicado ao terminar a "
                           "análise; os outros podem ser gerados depois, no botão \"Gerar Word…\".", "suave", True))
        self.modelos = [dict(m, secoes=list(m.get("secoes") or [])) for m in cfg.modelos_documento]
        self.modelo_padrao = QComboBox()
        self.modelo_padrao.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.modelo_padrao.setMinimumContentsLength(16)
        bm = botao("Editar modelos…", "ajustes", tam=14); bm.clicked.connect(self._editar_modelos)
        h = QHBoxLayout(); h.addWidget(self.modelo_padrao, 1); h.addWidget(bm)
        f2 = QFormLayout(); f2.setVerticalSpacing(10); f2.setHorizontalSpacing(16)
        f2.addRow("Modelo padrão deste computador:", h)
        v.addLayout(f2)
        self._preencher_modelos(cfg.modelo_padrao)
        v.addStretch()
        raiz.addWidget(pagina_rolavel(conteudo), 1)

        rod = QHBoxLayout(); rod.setContentsMargins(28, 10, 28, 20); rod.addStretch()
        bc = botao("Cancelar"); bc.clicked.connect(self.reject)
        bs = botao("Salvar", None, "primario"); bs.clicked.connect(self._ok)
        rod.addWidget(bc); rod.addWidget(bs)
        raiz.addLayout(rod)

    def _preencher_modelos(self, atual: str):
        self.modelo_padrao.clear()
        for m in self.modelos:
            self.modelo_padrao.addItem(m["nome"], m["nome"])
            self.modelo_padrao.setItemData(self.modelo_padrao.count() - 1, resumo_secoes(m["secoes"]), Qt.ToolTipRole)
        self.modelo_padrao.setCurrentIndex(max(0, self.modelo_padrao.findData(atual)))

    def _editar_modelos(self):
        dlg = DialogoModelos(self.modelos, self)
        if dlg.exec():
            atual = self.modelo_padrao.currentData()
            self.modelos = dlg.modelos
            self._preencher_modelos(atual)

    def _escolher_pasta(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta dos serviços", self.pasta.text())
        if d:
            self.pasta.setText(d)

    def _escolher_claude(self):
        arq, _ = QFileDialog.getOpenFileName(self, "Executável do Claude Code", str(Path.home()),
                                             "Executáveis (claude.exe claude.cmd);;Todos (*.*)")
        if arq:
            self.claude.setText(arq)

    def _aplicar(self, cfg: Config):
        from . import segredo
        cfg.provedor_ia = self.grupo_ia.checkedButton().property("chave")
        cfg.caminho_claude = self.claude.text().strip()
        if self.api_chave.text().strip():
            cfg.api_chave = segredo.cifrar(self.api_chave.text().strip())
        cfg.api_qualidade = "economico" if self.bt_eco.isChecked() else "maxima"
        cfg.foundry_endpoint = self.f_endpoint.text().strip()
        if self.f_chave.text().strip():
            cfg.foundry_chave = segredo.cifrar(self.f_chave.text().strip())
        cfg.foundry_implantacao = self.f_impl.text().strip()
        cfg.tema = self.tema.currentData()
        cfg.pasta_projetos = self.pasta.text().strip()
        cfg.modelo_whisper = self.whisper.currentData()
        cfg.timeout_ia_min = self.timeout.value()
        cfg.caminho_ffmpeg = self.ffmpeg.text().strip()
        cfg.modelos_documento = [dict(m) for m in self.modelos]
        cfg.modelo_padrao = self.modelo_padrao.currentData() or (self.modelos[0]["nome"] if self.modelos else "")

    def _validar(self) -> str:
        from . import segredo
        p = self.grupo_ia.checkedButton().property("chave")
        if p == "claude_api" and not (self.api_chave.text().strip() or segredo.decifrar(self.cfg.api_chave)):
            return "Informe a chave de API da Anthropic."
        if p == "foundry":
            if not self.f_endpoint.text().strip():
                return "Informe o endereço (Endpoint) ou o nome do recurso do Microsoft Foundry."
            if not (self.f_chave.text().strip() or segredo.decifrar(self.cfg.foundry_chave)):
                return "Informe a chave (Key) do Microsoft Foundry."
            if not self.f_impl.text().strip():
                return "Informe o nome da implantação (deployment) do Microsoft Foundry."
        return ""

    def _testar(self):
        erro = self._validar()
        if erro:
            QMessageBox.warning(self, "Configurações", erro); return
        tmp = Config(**vars(self.cfg))
        self._aplicar(tmp)
        prov = criar_provedor(tmp)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if tmp.provedor_ia == "claude_local":
                msg = f"Claude Code encontrado: {prov.verificar()}\n{tmp.claude()}"
            else:
                msg = prov.testar_conexao()
        except ErroIA as e:
            QApplication.restoreOverrideCursor()
            if tmp.provedor_ia == "claude_local":
                mostrar_erro_claude(self, str(e))
            else:
                QMessageBox.warning(self, "Testar conexão", str(e))
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Testar conexão", msg)

    def _ok(self):
        erro = self._validar()
        if erro:
            QMessageBox.warning(self, "Configurações", erro); return
        self._aplicar(self.cfg)
        self.cfg.salvar()
        self.accept()


def resumo_secoes(secoes) -> str:
    nomes = dict(SECOES)
    if set(secoes or []) >= set(nomes):
        return "documento completo"
    return ", ".join(nomes[k] for k, _ in SECOES if k in (secoes or []))


class DialogoModelos(QDialog):
    """Cria, renomeia e exclui modelos de documento e escolhe as seções de cada um."""

    def __init__(self, modelos: list[dict], pai=None):
        super().__init__(pai)
        self.modelos = [dict(m, secoes=list(m.get("secoes") or [])) for m in modelos]
        self.setWindowTitle("Modelos de documento")
        self.setMinimumSize(620, 460)
        raiz = QVBoxLayout(self); raiz.setContentsMargins(0, 0, 0, 0)
        conteudo = QWidget(); conteudo.setObjectName("dialogo")
        v = QVBoxLayout(conteudo); v.setContentsMargins(28, 24, 28, 12); v.setSpacing(10)
        v.addWidget(rotulo("Modelos de documento", "titulo_cartao"))
        v.addWidget(rotulo("A capa com a identificação do serviço sai sempre. As seções são numeradas na ordem, "
                           "sem buracos.", "suave", True))
        h = QHBoxLayout(); h.setSpacing(16)
        esq = QVBoxLayout()
        self.lista = QListWidget(); self.lista.setObjectName("modelos"); self.lista.setMinimumWidth(190)
        self.lista.currentRowChanged.connect(self._selecionar)
        esq.addWidget(self.lista, 1)
        bh = QHBoxLayout()
        b = botao("Novo", "mais", tam=13); b.clicked.connect(self._novo); bh.addWidget(b)
        self.bt_excluir = botao("Excluir", "lixeira", tam=13); self.bt_excluir.clicked.connect(self._excluir)
        bh.addWidget(self.bt_excluir); bh.addStretch()
        esq.addLayout(bh)
        h.addLayout(esq)
        dir_ = QVBoxLayout(); dir_.setSpacing(8)
        dir_.addWidget(rotulo("Nome do modelo", "suave"))
        self.nome = QLineEdit(); self.nome.setMaxLength(40); self.nome.textEdited.connect(self._renomear)
        dir_.addWidget(self.nome)
        dir_.addSpacing(4)
        dir_.addWidget(rotulo("Seções", "suave"))
        self.caixas = {}
        for chave, rot in SECOES:
            cb = QCheckBox(rot); cb.toggled.connect(self._marcar); self.caixas[chave] = cb
            dir_.addWidget(cb)
        dir_.addStretch()
        h.addLayout(dir_, 1)
        v.addLayout(h, 1)
        raiz.addWidget(conteudo, 1)
        rod = QHBoxLayout(); rod.setContentsMargins(28, 10, 28, 20); rod.addStretch()
        bc = botao("Cancelar"); bc.clicked.connect(self.reject)
        bo = botao("Salvar modelos", None, "primario"); bo.clicked.connect(self._ok)
        rod.addWidget(bc); rod.addWidget(bo)
        raiz.addLayout(rod)
        self._carregando = False
        for m in self.modelos:
            self.lista.addItem(m["nome"])
        self.lista.setCurrentRow(0 if self.modelos else -1)

    def _atual(self) -> dict | None:
        i = self.lista.currentRow()
        return self.modelos[i] if 0 <= i < len(self.modelos) else None

    def _selecionar(self, _i: int):
        m = self._atual()
        self._carregando = True
        self.nome.setEnabled(bool(m)); self.nome.setText(m["nome"] if m else "")
        for chave, cb in self.caixas.items():
            cb.setEnabled(bool(m)); cb.setChecked(bool(m) and chave in m["secoes"])
        self.bt_excluir.setEnabled(len(self.modelos) > 1)
        self._carregando = False

    def _renomear(self, texto: str):
        m = self._atual()
        if m:
            m["nome"] = texto.strip()
            self.lista.currentItem().setText(texto.strip() or "(sem nome)")

    def _marcar(self):
        m = self._atual()
        if m and not self._carregando:
            m["secoes"] = [k for k, _ in SECOES if self.caixas[k].isChecked()]

    def _novo(self):
        n, nome = 1, "Novo modelo"
        while any(m["nome"] == nome for m in self.modelos):
            n += 1; nome = f"Novo modelo {n}"
        self.modelos.append({"nome": nome, "secoes": ["contexto", "caminho"]})
        self.lista.addItem(nome); self.lista.setCurrentRow(len(self.modelos) - 1)
        self.nome.setFocus(); self.nome.selectAll()

    def _excluir(self):
        i = self.lista.currentRow()
        if len(self.modelos) > 1 and 0 <= i < len(self.modelos):
            self.modelos.pop(i); self.lista.takeItem(i)
            self.lista.setCurrentRow(min(i, len(self.modelos) - 1))

    def _ok(self):
        nomes = [m["nome"] for m in self.modelos]
        if any(not n for n in nomes):
            QMessageBox.warning(self, "Modelos de documento", "Dê um nome a todos os modelos."); return
        if len(set(n.lower() for n in nomes)) != len(nomes):
            QMessageBox.warning(self, "Modelos de documento", "Há dois modelos com o mesmo nome."); return
        vazio = next((m["nome"] for m in self.modelos if not m["secoes"]), None)
        if vazio:
            QMessageBox.warning(self, "Modelos de documento", f"Marque ao menos uma seção no modelo \"{vazio}\".")
            return
        self.accept()


class DialogoGerarWord(QDialog):
    """Gera o Word de um serviço já analisado com um ou mais modelos (um arquivo por modelo)."""

    def __init__(self, projeto: Projeto, cfg: Config, pai=None):
        super().__init__(pai)
        self.projeto, self.cfg = projeto, cfg
        self.setWindowTitle("Gerar Word")
        self.setMinimumSize(560, 560)
        raiz = QVBoxLayout(self); raiz.setContentsMargins(0, 0, 0, 0)
        conteudo = QWidget(); conteudo.setObjectName("dialogo")
        v = QVBoxLayout(conteudo); v.setContentsMargins(28, 24, 28, 12); v.setSpacing(8)
        v.addWidget(rotulo("Gerar Word", "titulo_cartao"))
        v.addWidget(rotulo("Escolha um ou mais modelos. Cada um vira um arquivo na pasta do serviço. "
                           "A IA não é chamada de novo.", "suave", True))
        self.marcados = {}
        for m in cfg.modelos_documento:
            cb = QCheckBox(f"{m['nome']}  —  {resumo_secoes(m.get('secoes'))}")
            cb.setChecked(m["nome"] == cfg.modelo_padrao)
            self.marcados[m["nome"]] = (cb, m); v.addWidget(cb)
        v.addSpacing(6)
        self.personal = QCheckBox("Seções avulsas (escolher agora)"); v.addWidget(self.personal)
        self.box_secoes = QWidget(); bv = QVBoxLayout(self.box_secoes); bv.setContentsMargins(28, 0, 0, 0)
        self.caixas = {}
        for chave, rot in SECOES:
            cb = QCheckBox(rot); cb.setChecked(chave in ("contexto", "caminho"))
            self.caixas[chave] = cb; bv.addWidget(cb)
        self.box_secoes.setVisible(False); self.personal.toggled.connect(self.box_secoes.setVisible)
        v.addWidget(self.box_secoes)
        v.addSpacing(6)
        self.resultado = QVBoxLayout(); self.resultado.setSpacing(6)
        v.addLayout(self.resultado)
        v.addStretch()
        raiz.addWidget(pagina_rolavel(conteudo), 1)
        rod = QHBoxLayout(); rod.setContentsMargins(28, 10, 28, 20)
        bp = botao("Abrir pasta", "pasta"); bp.clicked.connect(lambda: abrir_arquivo(projeto.pasta / "saida"))
        rod.addWidget(bp); rod.addStretch()
        bc = botao("Fechar"); bc.clicked.connect(self.accept)
        bg = botao("Gerar", "documento", "primario", 15); bg.clicked.connect(self._gerar)
        rod.addWidget(bc); rod.addWidget(bg)
        raiz.addLayout(rod)

    def escolhidos(self) -> list[dict]:
        modelos = [m for cb, m in self.marcados.values() if cb.isChecked()]
        if self.personal.isChecked():
            secoes = [k for k, _ in SECOES if self.caixas[k].isChecked()]
            if secoes:
                modelos.append({"nome": "Personalizado", "secoes": secoes})
        return modelos

    def _gerar(self):
        modelos = self.escolhidos()
        if not modelos:
            QMessageBox.warning(self, "Gerar Word", "Marque ao menos um modelo ou uma seção."); return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            arquivos = Pipeline(self.projeto, self.cfg).gerar_word(modelos)
        except PermissionError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Gerar Word", f"Não foi possível gravar o arquivo. Se ele estiver aberto no "
                                f"Word, feche e tente de novo.\n\n{e.filename or e}")
            return
        except Exception as e:  # noqa: BLE001 - mostra qualquer falha sem fechar o programa
            QApplication.restoreOverrideCursor()
            logging.getLogger(__name__).exception("Falha ao gerar o Word")
            QMessageBox.critical(self, "Gerar Word", f"Não foi possível gerar o Word: {e}")
            return
        QApplication.restoreOverrideCursor()
        while self.resultado.count():
            w = self.resultado.takeAt(0).widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        t = rotulo(f"{len(arquivos)} arquivo(s) gerado(s):", "suave"); self.resultado.addWidget(t)
        for arq in arquivos:
            f, fv = cartao("cartao_suave", 10)
            h = QHBoxLayout(); n = rotulo(arq.name, quebra=True); n.setTextFormat(Qt.PlainText)
            n.setStyleSheet("background:transparent"); h.addWidget(n, 1)
            b = botao("Abrir", "documento", "fantasma"); b.clicked.connect(lambda _=False, a=arq: abrir_arquivo(a))
            h.addWidget(b); fv.addLayout(h)
            self.resultado.addWidget(f)


class DialogoRefazer(QDialog):
    """Instruções para a IA refazer a análise: ajustar a atual ou refazer do zero."""

    ATALHOS = (
        ("Mais testes de exceção", "Inclua casos de teste de exceção e de limite para o que a fonte define."),
        ("Texto mais enxuto", "Deixe a descrição, as regras e os testes mais enxutos, sem perder informação."),
        ("Não acrescentar nada", "Remova tudo o que não estiver explicitamente na fonte (vídeo, chamado ou documento)."),
        ("Corrigir o caminho", "Corrija o caminho para: "),
    )

    def __init__(self, fonte: str, pai=None):
        super().__init__(pai)
        self.setWindowTitle("Refazer análise")
        self.setMinimumSize(640, 640)
        raiz = QVBoxLayout(self); raiz.setContentsMargins(0, 0, 0, 0)
        conteudo = QWidget(); conteudo.setObjectName("dialogo")
        v = QVBoxLayout(conteudo); v.setContentsMargins(28, 24, 28, 12); v.setSpacing(10)
        v.addWidget(rotulo("Refazer análise", "titulo_cartao"))
        v.addWidget(rotulo("Diga à IA o que mudar. A versão atual fica guardada e você pode voltar a ela "
                           "quando quiser.", "suave", True))
        self.op_ajuste = OpcaoIA("Ajustar a análise atual (recomendado)",
                                 "A IA muda só o que você pedir e mantém o resto. Mais rápido e mais barato.")
        self.op_zero = OpcaoIA("Refazer do zero",
                               f"A IA lê de novo {fonte} e as telas e refaz toda a análise com as suas instruções. "
                               "Use quando a análise saiu muito fora.")
        grupo = QButtonGroup(self)
        for op in (self.op_ajuste, self.op_zero):
            grupo.addButton(op.radio); op.campos.setVisible(False); v.addWidget(op)
        self.op_ajuste.radio.setChecked(True)
        v.addSpacing(4)
        v.addWidget(rotulo("Instruções para a IA", "suave"))
        self.instr = QPlainTextEdit(); self.instr.setMinimumHeight(130)
        self.instr.setPlaceholderText("Ex.: Remova a regra RN04. O botão também deve ficar disponível na alteração do "
                                      "pedido. Use o termo \"Valor Frete\" em vez de \"frete\".")
        v.addWidget(self.instr)
        v.addWidget(rotulo("Atalhos (acrescentam o texto às instruções, que você pode editar):", "fraco"))
        at = QGridLayout(); at.setHorizontalSpacing(8); at.setVerticalSpacing(6)
        for i, (rot, texto) in enumerate(self.ATALHOS):
            b = botao(rot, "mais", tam=13); b.clicked.connect(lambda _=False, t=texto: self._atalho(t))
            b.setToolTip(texto)
            at.addWidget(b, i // 2, i % 2)
        v.addLayout(at)
        v.addStretch()
        raiz.addWidget(conteudo, 1)
        rod = QHBoxLayout(); rod.setContentsMargins(28, 10, 28, 20); rod.addStretch()
        bc = botao("Cancelar"); bc.clicked.connect(self.reject)
        bo = botao("Refazer", "refazer", "primario", 15); bo.clicked.connect(self._ok)
        rod.addWidget(bc); rod.addWidget(bo)
        raiz.addLayout(rod)

    def _atalho(self, texto: str):
        atual = self.instr.toPlainText().rstrip()
        self.instr.setPlainText((atual + "\n" if atual else "") + texto)
        c = self.instr.textCursor(); c.movePosition(c.MoveOperation.End); self.instr.setTextCursor(c)
        self.instr.setFocus()

    @property
    def modo(self) -> str:
        return "zero" if self.op_zero.radio.isChecked() else "ajuste"

    @property
    def instrucoes(self) -> str:
        return self.instr.toPlainText().strip()

    def _ok(self):
        if len(self.instrucoes) < 5:
            QMessageBox.warning(self, "Refazer análise", "Escreva as instruções para a IA.")
            self.instr.setFocus(); return
        self.accept()


# ====================================================================== janela
class Janela(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = Config.carregar()
        self.setWindowTitle(f"Gerador de Serviços TID {__version__}")
        if marca.icone().exists():
            self.setWindowIcon(QIcon(str(marca.icone())))
        self.resize(1240, 800)
        self.setMinimumSize(1100, 660)         # abaixo disso os botões das telas não cabem
        self.projeto: Projeto | None = None
        self.thread: QThread | None = None
        self.trab: Trabalhador | None = None
        tema.T.update(tema.TEMAS.get(self.cfg.tema, tema.TEMAS["claro"]))

        raiz = QWidget(); raiz.setObjectName("fundo")
        rv = QVBoxLayout(raiz); rv.setContentsMargins(0, 0, 0, 0); rv.setSpacing(0)

        # ---- barra superior
        topo = QFrame(); topo.setObjectName("topo"); topo.setFixedHeight(64)
        th = QHBoxLayout(topo); th.setContentsMargins(20, 0, 14, 0); th.setSpacing(14)
        self.logo = QLabel(); th.addWidget(self.logo)
        div = QFrame(); div.setObjectName("divisor"); div.setFixedHeight(26); th.addWidget(div)
        th.addWidget(rotulo("Gerador de Serviços", "nome_app"))
        th.addStretch()
        self.bt_tema = botao("", None, "icone"); self.bt_tema.clicked.connect(self._alternar_tema)
        th.addWidget(self.bt_tema)
        bcfg = botao("", "ajustes", "icone", 18); bcfg.setToolTip("Configurações"); bcfg.clicked.connect(self._config)
        th.addWidget(bcfg)
        rv.addWidget(topo)

        corpo = QHBoxLayout(); corpo.setContentsMargins(0, 0, 0, 0); corpo.setSpacing(0)
        # ---- lateral
        lat = QFrame(); lat.setObjectName("lateral"); lat.setFixedWidth(300)
        lv = QVBoxLayout(lat); lv.setContentsMargins(16, 18, 16, 16); lv.setSpacing(12)
        bn = botao("Novo serviço", "mais", "primario", 16); bn.clicked.connect(self._novo)
        lv.addWidget(bn)
        self.busca = QLineEdit(); self.busca.setObjectName("busca"); self.busca.setPlaceholderText("Buscar serviço…")
        self.busca.setClearButtonEnabled(True)
        self._acao_busca = self.busca.addAction(QIcon(), QLineEdit.LeadingPosition)
        self.busca.textChanged.connect(self._filtrar)
        lv.addWidget(self.busca)
        lv.addSpacing(4)
        lv.addWidget(rotulo("SERVIÇOS", "rotulo_secao"))
        self.lista = QListWidget(); self.lista.setObjectName("servicos")
        self.lista.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.lista.itemClicked.connect(self._selecionar)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu_lista)
        lv.addWidget(self.lista, 1)
        lv.addWidget(rotulo(f"v{__version__}", "fraco"))
        corpo.addWidget(lat)

        # ---- páginas
        self.paginas = QStackedWidget()
        self.p_vazia = PaginaVazia(); self.p_vazia.novo.connect(self._novo)
        self.p_novo = PaginaNovo(self.cfg); self.p_novo.criar.connect(self._criar)
        self.p_proj = PaginaProjeto()
        self.p_proj.continuar.connect(self._executar)
        self.p_proj.pausar.connect(self._pausar)
        self.p_proj.refazer.connect(self._refazer)
        self.p_proj.abrir_pasta.connect(lambda: self.projeto and abrir_arquivo(self.projeto.pasta))
        self.p_proj.excluir.connect(lambda: self._excluir())
        self.p_perg = PaginaPerguntas(); self.p_perg.salvar.connect(self._respostas)
        self.p_perg.excluir.connect(lambda: self._excluir())
        self.p_res = PaginaResultado(); self.p_res.refazer.connect(self._refazer)
        self.p_res.copiado.connect(lambda: self.toast.mostrar("Texto copiado"))
        self.p_res.abrir_doc.connect(lambda: abrir_arquivo(self.projeto.pasta / self.projeto.dados["documento"]))
        self.p_res.abrir_pasta.connect(lambda: abrir_arquivo(self.projeto.pasta))
        self.p_res.excluir.connect(lambda: self._excluir())
        self.p_res.refazer_analise.connect(self._refazer_analise)
        self.p_res.gerar_word.connect(self._gerar_word)
        self.p_res.abrir_versao.connect(self._abrir_versao)
        self.p_res.usar_versao.connect(self._usar_versao)
        for p in (self.p_vazia, self.p_novo, self.p_proj, self.p_perg, self.p_res):
            self.paginas.addWidget(p)
        corpo.addWidget(self.paginas, 1)
        rv.addLayout(corpo, 1)
        self.setCentralWidget(raiz)
        self.toast = Toast(raiz)

        self.aplicar_tema(self.cfg.tema)
        self._carregar_lista()
        self.paginas.setCurrentWidget(self.p_vazia)

    # ---------------------------------------------------------- tema
    def aplicar_tema(self, nome: str):
        tema.T.clear(); tema.T.update(tema.TEMAS.get(nome, tema.TEMAS["claro"]))
        app = QApplication.instance()
        app.setPalette(tema.paleta_qt(tema.T))
        app.setStyleSheet(tema.qss(tema.T))
        escuro = nome == "escuro"
        if marca.logo(escuro).exists():
            self.logo.setPixmap(QPixmap(str(marca.logo(escuro))).scaledToHeight(34, Qt.SmoothTransformation))
        self.bt_tema.setToolTip("Usar tema claro" if escuro else "Usar tema escuro")
        self.bt_tema.setIcon(tema.icone("sol" if escuro else "lua", tema.T["texto"], 18))
        self.bt_tema.setIconSize(QSize(18, 18))
        self._acao_busca.setIcon(tema.icone("busca", tema.T["fraco"], 16))
        ICONES.atualizar()
        self.update()

    def _alternar_tema(self):
        self.cfg.tema = "claro" if self.cfg.tema == "escuro" else "escuro"
        self.cfg.salvar()
        self.aplicar_tema(self.cfg.tema)

    # ---------------------------------------------------------- lista
    def _carregar_lista(self, selecionar: Path | None = None):
        self.lista.clear()
        for p in Projeto.listar(self.cfg.pasta_projetos):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, str(p.pasta))
            w = ItemServico(p)
            it.setSizeHint(QSize(260, w.sizeHint().height()))
            self.lista.addItem(it)
            self.lista.setItemWidget(it, w)
            if selecionar and Path(selecionar) == p.pasta:
                self.lista.setCurrentItem(it)
        self._filtrar(self.busca.text())

    def _filtrar(self, texto: str):
        t = texto.strip().lower()
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            it.setHidden(bool(t) and t not in self.lista.itemWidget(it).nome.lower())

    def _selecionar(self, it: QListWidgetItem):
        if self._rodando():
            QMessageBox.information(self, "Em andamento", "Pause o serviço atual antes de abrir outro.")
            return
        self.projeto = Projeto.abrir(it.data(Qt.UserRole))
        self._mostrar_projeto()

    def _mostrar_projeto(self):
        p = self.projeto
        prox = p.proxima_etapa()
        if prox is None:
            self.p_res.mostrar(p); self.paginas.setCurrentWidget(self.p_res)
        elif prox == "respondido":
            an = p.ler_json("ia/analise_inicial.json")
            self.p_perg.mostrar(an["perguntas"], p.dados.get("respostas", {})); self.paginas.setCurrentWidget(self.p_perg)
        else:
            self.p_proj.mostrar(p, self._rodando()); self.paginas.setCurrentWidget(self.p_proj)

    def _menu_lista(self, pos):
        it = self.lista.itemAt(pos)
        if not it:
            return
        pasta = Path(it.data(Qt.UserRole))
        m = QMenu(self)
        a_abrir = m.addAction(tema.icone("pasta", tema.T["texto"], 16), "Abrir pasta")
        m.addSeparator()
        a_excluir = m.addAction(tema.icone("lixeira", tema.T["erro"], 16), "Excluir serviço")
        esc = m.exec(self.lista.viewport().mapToGlobal(pos))
        if esc is a_abrir:
            abrir_arquivo(pasta)
        elif esc is a_excluir:
            self._excluir(pasta)

    def _excluir(self, pasta: Path | None = None):
        pasta = Path(pasta) if pasta else (self.projeto.pasta if self.projeto else None)
        if pasta is None:
            return
        if self._rodando() and self.projeto and self.projeto.pasta == pasta:
            QMessageBox.information(self, "Em andamento", "Pause o serviço antes de excluí-lo.")
            return
        try:
            alvo = Projeto.abrir(pasta)
        except (OSError, ValueError):
            self._carregar_lista()
            return
        caixa = QMessageBox(self)
        caixa.setIcon(QMessageBox.Warning)
        caixa.setWindowTitle("Excluir serviço")
        caixa.setText(f"Excluir o serviço \"{alvo.nome}\"?")
        caixa.setInformativeText("A pasta do serviço (vídeo, telas e documentos) será enviada para a "
                                 "Lixeira do Windows. Dá para recuperá-la de lá, se precisar.")
        bt_sim = caixa.addButton("Excluir", QMessageBox.DestructiveRole)
        bt_sim.setObjectName("perigo")
        bt_sim.style().unpolish(bt_sim); bt_sim.style().polish(bt_sim)
        caixa.addButton("Cancelar", QMessageBox.RejectRole)
        caixa.exec()
        if caixa.clickedButton() is not bt_sim:
            return
        try:
            alvo.excluir()
            aviso = "Serviço enviado para a Lixeira"
        except Exception as e:
            if QMessageBox.question(
                    self, "Excluir definitivamente?",
                    f"Não foi possível enviar para a Lixeira ({e}).\n\n"
                    "Excluir a pasta definitivamente? Esta ação não pode ser desfeita.") != QMessageBox.Yes:
                return
            try:
                alvo.excluir(definitivo=True)
                aviso = "Serviço excluído"
            except OSError as e2:
                QMessageBox.critical(self, "Erro", f"Não foi possível excluir: {e2}")
                return
        if self.projeto and self.projeto.pasta == pasta:
            self.projeto = None
            self.paginas.setCurrentWidget(self.p_vazia)
        self._carregar_lista(self.projeto.pasta if self.projeto else None)
        self.toast.mostrar(aviso)

    # ---------------------------------------------------------- ações
    def _novo(self):
        if self._rodando():
            QMessageBox.information(self, "Em andamento", "Pause o serviço atual antes de iniciar outro.")
            return
        self.lista.clearSelection(); self.p_novo.limpar(); self.paginas.setCurrentWidget(self.p_novo)

    def _criar(self, fontes, nome, solic, sugestoes=False):
        try:
            if len(fontes) > 1:
                self.projeto = Projeto.criar_multiplo(self.cfg.pasta_projetos, nome, fontes, solic, sugestoes)
                self._carregar_lista(self.projeto.pasta)
                self._executar()
                return
            tipo, origem = fontes[0]["tipo"], fontes[0]["origem"]
            if tipo == "chamado":
                self.projeto = Projeto.criar_de_chamado(self.cfg.pasta_projetos, nome, origem, solic, sugestoes)
                self.cfg.chamado_sugestoes = sugestoes; self.cfg.salvar()   # lembra a última escolha
            elif tipo == "documento":
                self.projeto = Projeto.criar_de_documento(self.cfg.pasta_projetos, nome, origem, solic, sugestoes)
                self.cfg.chamado_sugestoes = sugestoes; self.cfg.salvar()
            elif tipo == "link":
                self.projeto = Projeto.criar_de_link(self.cfg.pasta_projetos, nome, origem, solic)
            else:
                self.projeto = Projeto.criar(self.cfg.pasta_projetos, nome, origem, solic)
        except OSError as e:
            QMessageBox.critical(self, "Erro", f"Não foi possível criar o projeto: {e}")
            return
        self._carregar_lista(self.projeto.pasta)
        self._executar()

    def _executar(self):
        if self._rodando() or not self.projeto:
            return
        self.thread = QThread()
        self.trab = Trabalhador(self.projeto, self.cfg)
        self.trab.moveToThread(self.thread)
        self.thread.started.connect(self.trab.rodar)
        # Atenção: só métodos de objetos da interface aqui. Uma lambda ligada a um sinal da thread
        # de processamento roda NA thread de processamento, e mexer na tela fora da thread principal
        # derruba o programa de forma aleatória.
        self.trab.aviso.connect(self._ao_aviso)
        self.trab.terminou.connect(self._fim)
        self.p_proj.mostrar(self.projeto, True)
        self.p_proj.progresso("Iniciando…", -1)
        self.paginas.setCurrentWidget(self.p_proj)
        self.thread.start()

    def _ao_aviso(self, msg: str, frac: float):
        """Progresso vindo da thread de processamento (entregue na thread da interface)."""
        if self.projeto is not None:
            self.p_proj.mostrar(self.projeto, True)
        self.p_proj.progresso(msg, frac)

    def _pausar(self):
        if self.trab:
            self.p_proj.progresso("Pausando… a etapa em andamento será descartada.", -1)
            self.trab.pipe.cancelar()

    def _fim(self, status: str, msg: str):
        self.thread.quit(); self.thread.wait()
        self.thread = None; self.trab = None
        self.projeto = Projeto.abrir(self.projeto.pasta)
        self._carregar_lista(self.projeto.pasta)
        self._mostrar_projeto()
        if status == "claude":
            mostrar_erro_claude(self, msg)
        elif status == "erro":
            QMessageBox.warning(self, "Erro", f"{msg}\n\nO progresso até aqui foi salvo.")
        elif status == "ok":
            v = self.projeto.versoes[-1] if self.projeto.versoes else None
            self.toast.mostrar(f"Versão {v['n']} gerada" if v and v["n"] > 1 else "Documentação gerada")

    def _respostas(self, resp: dict, finalizar: bool):
        Pipeline(self.projeto, self.cfg).salvar_respostas(resp, finalizar)
        self._carregar_lista(self.projeto.pasta)
        if finalizar:
            self._executar()
        else:
            self.toast.mostrar("Respostas salvas — continue quando quiser")

    def _refazer_analise(self):
        if not self.projeto or self._rodando():
            return
        fonte = {"chamado": "o chamado", "documento": "o documento", "multiplo": "as fontes"}.get(
            self.projeto.tipo, "a transcrição do vídeo")
        d = DialogoRefazer(fonte, self)
        if not d.exec():
            return
        try:
            self.projeto.preparar_refazer(d.modo, d.instrucoes)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "Refazer análise", f"Não foi possível preparar a refação: {e}")
            return
        self._carregar_lista(self.projeto.pasta)
        self._executar()

    def _gerar_word(self):
        if self.projeto:
            DialogoGerarWord(self.projeto, self.cfg, self).exec()
            self._carregar_lista(self.projeto.pasta)

    def _abrir_versao(self, n: int):
        v = next((v for v in self.projeto.versoes if v["n"] == n), None)
        if v:
            abrir_arquivo(self.projeto.pasta / v["documento"])

    def _usar_versao(self, n: int):
        if QMessageBox.question(self, "Versões", f"Voltar a usar a versão {n}? O texto de abertura e o "
                                "documento passam a ser os dela. As outras versões continuam guardadas.") != QMessageBox.Yes:
            return
        try:
            self.projeto.restaurar_versao(n)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, "Versões", f"Não foi possível voltar à versão {n}: {e}")
            return
        self.projeto = Projeto.abrir(self.projeto.pasta)
        self._carregar_lista(self.projeto.pasta)
        self._mostrar_projeto()
        self.toast.mostrar(f"Usando a versão {n}")

    def _refazer(self, etapa: str):
        if not self.projeto:
            return
        rot = dict(ETAPAS)[etapa]
        if QMessageBox.question(self, "Refazer", f"Refazer a partir de \"{rot}\"? "
                                "As etapas seguintes serão geradas novamente.") != QMessageBox.Yes:
            return
        self.projeto.reabrir_a_partir(etapa)
        self._carregar_lista(self.projeto.pasta)
        if etapa == "respondido":
            self._mostrar_projeto()
        else:
            self._executar()

    def _config(self):
        if DialogoConfig(self.cfg, self).exec():
            self.aplicar_tema(self.cfg.tema)
            self._carregar_lista()

    def _rodando(self) -> bool:
        return self.thread is not None

    def closeEvent(self, ev):
        if self._rodando():
            if QMessageBox.question(self, "Sair", "Há uma etapa em andamento. Pausar e sair? "
                                    "O que já foi concluído fica salvo.") != QMessageBox.Yes:
                ev.ignore(); return
            self.trab.pipe.cancelar()
            self.thread.quit(); self.thread.wait(15000)
        ev.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")          # aparência igual em qualquer Windows, base para o tema
    w = Janela(); w.show()
    sys.exit(app.exec())
