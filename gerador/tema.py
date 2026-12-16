"""Temas claro/escuro, folha de estilo (QSS) e ícones de linha da interface.

Ícones: desenhos do conjunto Lucide (licença ISC), redesenhados na cor do tema.
"""
import tempfile
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import marca

FONTES = '"Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif'

TEMAS = {
    "claro": {
        "fundo": "#F5F5F7", "superficie": "#FFFFFF", "superficie2": "#F2F2F5", "borda": "#E4E4E8",
        "borda_forte": "#D2D2D8", "texto": "#1D1D22", "suave": "#6E6E78", "fraco": "#A0A0AA",
        "primaria": "#" + marca.VERMELHO, "primaria_hover": "#8E1F19", "primaria_texto": "#FFFFFF",
        "primaria_suave": "#F8EAE9", "sucesso": "#1F8A4C", "sucesso_suave": "#E5F3EA",
        "alerta": "#A8650B", "alerta_suave": "#FBF0DC", "erro": "#C0392B", "erro_suave": "#FBE8E6",
        "selecao": "#F8EAE9",
    },
    "escuro": {
        "fundo": "#121215", "superficie": "#1B1B1F", "superficie2": "#232328", "borda": "#2C2C33",
        "borda_forte": "#3A3A42", "texto": "#ECECEF", "suave": "#A0A0AB", "fraco": "#6C6C76",
        "primaria": "#D64239", "primaria_hover": "#E2564D", "primaria_texto": "#FFFFFF",
        "primaria_suave": "#3A1E1C", "sucesso": "#43B97A", "sucesso_suave": "#173023",
        "alerta": "#E3A847", "alerta_suave": "#352A12", "erro": "#EA5E52", "erro_suave": "#3B1D1A",
        "selecao": "#2B1C1C",
    },
}

T = dict(TEMAS["claro"])   # tema em uso (lido pelos widgets desenhados à mão)

ICONES = {
    "mais": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "busca": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "ajustes": '<line x1="21" x2="14" y1="4" y2="4"/><line x1="10" x2="3" y1="4" y2="4"/>'
               '<line x1="21" x2="12" y1="12" y2="12"/><line x1="8" x2="3" y1="12" y2="12"/>'
               '<line x1="21" x2="16" y1="20" y2="20"/><line x1="12" x2="3" y1="20" y2="20"/>'
               '<line x1="14" x2="14" y1="2" y2="6"/><line x1="8" x2="8" y1="10" y2="14"/>'
               '<line x1="16" x2="16" y1="18" y2="22"/>',
    "copiar": '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/>'
              '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    "documento": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>'
                 '<path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "pasta": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4'
             'a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "refazer": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "play": '<polygon points="6 3 20 12 6 21 6 3"/>',
    "pausa": '<rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/>',
    "video": '<path d="m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"/>'
             '<rect x="2" y="6" width="14" height="12" rx="2"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/>'
              '<line x1="12" x2="12" y1="3" y2="15"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "sol": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/>'
           '<path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/>'
           '<path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    "lua": '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    "ideia": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5'
             '.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    "salvar": '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5'
              'a2 2 0 0 1 2-2z"/><path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7"/><path d="M7 3v4a1 1 0 0 0 1 1h7"/>',
    "seta": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "alerta": '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/>'
              '<line x1="12" x2="12.01" y1="16" y2="16"/>',
    "lixeira": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
               '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/>'
               '<line x1="14" x2="14" y1="11" y2="17"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
            '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "monitor": '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/>'
               '<line x1="12" x2="12" y1="17" y2="21"/>',
    "chamado": '<path d="M2 9a3 3 0 0 1 0 6v2a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-2a3 3 0 0 1 0-6V7a2 2 0 0 0-2-2H4'
               'a2 2 0 0 0-2 2Z"/><path d="M13 5v2"/><path d="M13 17v2"/><path d="M13 11v2"/>',
    "chevron": '<path d="m6 9 6 6 6-6"/>',
    "relogio": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "usuario": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
}


def svg(nome: str, cor: str, espessura: float = 2.0) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{cor}" '
            f'stroke-width="{espessura}" stroke-linecap="round" stroke-linejoin="round">{ICONES[nome]}</svg>')


def pixmap(nome: str, cor: str, tam: int = 18, escala: float = 2.0) -> QPixmap:
    px = QPixmap(int(tam * escala), int(tam * escala))
    px.fill(Qt.transparent)
    r = QSvgRenderer(QByteArray(svg(nome, cor).encode()))
    p = QPainter(px)
    r.render(p, QRectF(0, 0, px.width(), px.height()))
    p.end()
    px.setDevicePixelRatio(escala)
    return px


def icone(nome: str, cor: str, tam: int = 18) -> QIcon:
    return QIcon(pixmap(nome, cor, tam))


_PASTA_TMP = Path(tempfile.gettempdir()) / "GeradorServicosTID"


def _arquivo_svg(nome: str, cor: str) -> str:
    _PASTA_TMP.mkdir(exist_ok=True)
    arq = _PASTA_TMP / f"{nome}_{cor.strip('#')}.svg"
    if not arq.exists():
        arq.write_text(svg(nome, cor), encoding="utf-8")
    return arq.as_posix()


def paleta_qt(t: dict) -> QPalette:
    p = QPalette()
    c = lambda k: QColor(t[k])
    p.setColor(QPalette.Window, c("fundo"))
    p.setColor(QPalette.WindowText, c("texto"))
    p.setColor(QPalette.Base, c("superficie"))
    p.setColor(QPalette.AlternateBase, c("superficie2"))
    p.setColor(QPalette.Text, c("texto"))
    p.setColor(QPalette.Button, c("superficie"))
    p.setColor(QPalette.ButtonText, c("texto"))
    p.setColor(QPalette.Highlight, c("primaria"))
    p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ToolTipBase, c("superficie2"))
    p.setColor(QPalette.ToolTipText, c("texto"))
    p.setColor(QPalette.PlaceholderText, c("fraco"))
    p.setColor(QPalette.Disabled, QPalette.Text, c("fraco"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, c("fraco"))
    return p


def qss(t: dict) -> str:
    chevron = _arquivo_svg("chevron", t["suave"])
    return f"""
* {{ font-family: {FONTES}; font-size: 10pt; }}
QWidget {{ color: {t['texto']}; }}
QMainWindow, QWidget#fundo, QWidget#pagina, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t['fundo']}; }}
QDialog, QMessageBox {{ background: {t['superficie']}; }}
QToolTip {{ background: {t['superficie2']}; color: {t['texto']}; border: 1px solid {t['borda']}; padding: 6px; border-radius: 6px; }}

/* barra superior e lateral */
QFrame#topo {{ background: {t['superficie']}; border: none; border-bottom: 1px solid {t['borda']}; }}
QFrame#lateral {{ background: {t['superficie']}; border: none; border-right: 1px solid {t['borda']}; }}
QFrame#divisor {{ background: {t['borda']}; max-width: 1px; min-width: 1px; }}
QLabel#nome_app {{ color: {t['suave']}; font-size: 11pt; }}
QLabel#rotulo_secao {{ color: {t['fraco']}; font-size: 8pt; font-weight: 600; letter-spacing: 1px; }}

/* tipografia */
QLabel#titulo {{ font-size: 20pt; font-weight: 600; }}
QLabel#subtitulo, QLabel#suave {{ color: {t['suave']}; }}
QLabel#titulo_cartao {{ font-size: 11.5pt; font-weight: 600; }}
QLabel#numero {{ font-size: 20pt; font-weight: 600; }}
QLabel#fraco {{ color: {t['fraco']}; font-size: 9pt; }}

/* cartões */
QFrame#cartao {{ background: {t['superficie']}; border: 1px solid {t['borda']}; border-radius: 12px; }}
QFrame#cartao_suave {{ background: {t['superficie2']}; border: none; border-radius: 10px; }}
QFrame#aviso_erro {{ background: {t['erro_suave']}; border: none; border-radius: 10px; }}
QFrame#aviso_erro QLabel {{ color: {t['erro']}; }}
QFrame#dropzone {{ background: {t['superficie2']}; border: 2px dashed {t['borda_forte']}; border-radius: 12px; }}
QFrame#dropzone[ativo="true"] {{ border-color: {t['primaria']}; background: {t['primaria_suave']}; }}

/* seletor de origem (segmentos) */
QFrame#segmentos {{ background: {t['superficie2']}; border-radius: 10px; }}
QPushButton#segmento {{ background: transparent; border: none; color: {t['suave']}; padding: 7px 16px; border-radius: 8px; }}
QPushButton#segmento:hover {{ color: {t['texto']}; }}
QPushButton#segmento:checked {{ background: {t['superficie']}; color: {t['texto']}; border: 1px solid {t['borda']}; }}
QFrame#opcao {{ background: {t['superficie']}; border: 1px solid {t['borda']}; border-radius: 12px; }}
QFrame#opcao[sel="true"] {{ border: 2px solid {t['primaria']}; }}
QWidget#dialogo {{ background: {t['superficie']}; }}
QRadioButton, QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 2px solid {t['borda_forte']};
    background: {t['superficie']}; }}
QCheckBox::indicator:hover {{ border-color: {t['primaria']}; }}
QCheckBox::indicator:checked {{ background: {t['primaria']}; border-color: {t['primaria']};
    image: url("{_arquivo_svg('check', '#FFFFFF')}"); }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 10px; border: 2px solid {t['borda_forte']};
    background: {t['superficie']}; }}
QRadioButton::indicator:hover {{ border-color: {t['primaria']}; }}
QRadioButton::indicator:checked {{ border: 6px solid {t['primaria']}; background: {t['primaria_texto']}; width: 8px; height: 8px; }}
QLineEdit:disabled, QComboBox:disabled {{ background: {t['superficie2']}; color: {t['fraco']}; border-color: {t['borda']}; }}
QPushButton#segmento:disabled {{ color: {t['fraco']}; }}
QPushButton#segmento:checked:disabled {{ background: {t['superficie2']}; color: {t['fraco']}; border-color: {t['borda']}; }}
QFrame#painel_link {{ background: {t['superficie2']}; border: none; border-radius: 12px; }}

/* etiquetas de status */
QLabel[chip="true"] {{ border-radius: 9px; padding: 2px 9px; font-size: 8.5pt; font-weight: 600; }}
QLabel[tom="ok"] {{ background: {t['sucesso_suave']}; color: {t['sucesso']}; }}
QLabel[tom="alerta"] {{ background: {t['alerta_suave']}; color: {t['alerta']}; }}
QLabel[tom="erro"] {{ background: {t['erro_suave']}; color: {t['erro']}; }}
QLabel[tom="andamento"] {{ background: {t['primaria_suave']}; color: {t['primaria']}; }}
QLabel[tom="neutro"] {{ background: {t['superficie2']}; color: {t['suave']}; }}

/* botões */
QPushButton {{ border-radius: 8px; padding: 8px 16px; font-weight: 600; border: 1px solid {t['borda_forte']};
              background: {t['superficie']}; color: {t['texto']}; }}
QPushButton:hover {{ background: {t['superficie2']}; }}
QPushButton:disabled {{ color: {t['fraco']}; border-color: {t['borda']}; background: {t['superficie']}; }}
QPushButton#primario {{ background: {t['primaria']}; color: {t['primaria_texto']}; border: none; }}
QPushButton#primario:hover {{ background: {t['primaria_hover']}; }}
QPushButton#primario:disabled {{ background: {t['borda']}; color: {t['fraco']}; }}
QPushButton#perigo {{ background: {t['erro']}; color: #FFFFFF; border: none; }}
QPushButton#perigo:hover {{ background: {t['primaria_hover']}; }}
QPushButton#fantasma {{ background: transparent; border: none; color: {t['suave']}; padding: 8px 10px; }}
QPushButton#fantasma:hover {{ background: {t['superficie2']}; color: {t['texto']}; }}
QPushButton#icone {{ background: transparent; border: none; padding: 8px; border-radius: 8px; }}
QPushButton#icone:hover {{ background: {t['superficie2']}; }}

QMenu {{ background: {t['superficie']}; border: 1px solid {t['borda']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px 8px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['superficie2']}; }}
QMenu::separator {{ height: 1px; background: {t['borda']}; margin: 4px 6px; }}

/* campos */
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{ background: {t['superficie']}; border: 1px solid {t['borda_forte']};
    border-radius: 8px; padding: 7px 10px; selection-background-color: {t['primaria']}; selection-color: white; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {t['primaria']}; }}
QLineEdit#busca {{ background: {t['superficie2']}; border: 1px solid transparent; padding-left: 8px; }}
QLineEdit#busca:focus {{ border: 1px solid {t['primaria']}; background: {t['superficie']}; }}
QPlainTextEdit#leitura {{ background: {t['superficie2']}; border: none; padding: 12px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {t['superficie']}; border: 1px solid {t['borda']}; border-radius: 8px;
    selection-background-color: {t['primaria_suave']}; selection-color: {t['texto']}; padding: 4px; outline: none; }}

/* lista de serviços */
QListWidget#servicos {{ background: transparent; border: none; outline: none; }}
QListWidget#servicos::item {{ border-radius: 10px; margin: 1px 0; padding: 0; }}
QListWidget#servicos::item:hover {{ background: {t['superficie2']}; }}
QListWidget#servicos::item:selected {{ background: {t['selecao']}; }}
QListWidget#modelos {{ background: {t['superficie']}; border: 1px solid {t['borda_forte']}; border-radius: 8px;
    padding: 4px; outline: none; }}
QListWidget#modelos::item {{ border-radius: 6px; padding: 7px 8px; color: {t['texto']}; }}
QListWidget#modelos::item:hover {{ background: {t['superficie2']}; }}
QListWidget#modelos::item:selected {{ background: {t['selecao']}; color: {t['texto']}; }}

/* progresso */
QProgressBar {{ background: {t['superficie2']}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {t['primaria']}; border-radius: 3px; }}

/* rolagem fina */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['borda_forte']}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['fraco']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QScrollBar:horizontal {{ height: 0; }}

QLabel#toast {{ background: {t['texto']}; color: {t['fundo']}; border-radius: 10px; padding: 10px 18px; font-weight: 600; }}
"""
