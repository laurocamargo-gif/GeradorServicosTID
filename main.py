"""Ponto de entrada do Gerador de Serviços TID.

    python main.py                       abre a interface
    python main.py --cli VIDEO|LINK|CHAMADO.txt NOME [SOLICITANTE]   roda sem interface (para testes)
    python main.py --cli --continuar PASTA          continua um projeto salvo
"""
import sys


def cli(args: list[str]) -> int:
    from gerador.config import Config
    from gerador.pipeline import Interrompido, Pipeline
    from gerador.projeto import Projeto

    cfg = Config.carregar()
    if args and args[0] == "--continuar":
        p = Projeto.abrir(args[1])
    else:
        origem, nome = args[0], args[1]
        sol = args[2] if len(args) > 2 else ""
        if origem.startswith(("http://", "https://")):
            p = Projeto.criar_de_link(cfg.pasta_projetos, nome, origem, sol)
        elif origem.lower().endswith(".txt"):          # arquivo de chamado (base64 do histórico)
            p = Projeto.criar_de_chamado(cfg.pasta_projetos, nome, origem, sol)
        elif origem.lower().endswith((".docx", ".pdf")):  # documento pronto
            p = Projeto.criar_de_documento(cfg.pasta_projetos, nome, origem, sol)
        else:
            p = Projeto.criar(cfg.pasta_projetos, nome, origem, sol)
    print(f"Projeto: {p.pasta}")
    pipe = Pipeline(p, cfg, lambda m, f=None: print(m + (f" {f:.0%}" if f is not None else ""), flush=True))
    try:
        pipe.executar()
    except Interrompido as e:
        an = p.ler_json("ia/analise_inicial.json") or {}
        print(f"\n{e}")
        for q in an.get("perguntas", []):
            print(f"  {q['id']}: {q['pergunta']}\n      sugestão: {q['sugestao']}")
        print("\nResponda pela interface, ou edite 'respostas' em projeto.json e marque 'respondido'.")
        return 2
    print(f"Documento: {p.pasta / p.dados['documento']}")
    return 0


def preparar_registro() -> None:
    """Grava erros e falhas em %APPDATA%/GeradorServicosTID/logs.

    No executável não há console: sem isto, mensagens de erro não têm para onde ir e uma falha
    grave fecha o programa sem deixar pista.
    """
    import faulthandler
    import threading
    import traceback
    from datetime import datetime
    from gerador.config import pasta_app

    pasta = pasta_app() / "logs"
    pasta.mkdir(parents=True, exist_ok=True)
    log = open(pasta / "gerador.log", "a", encoding="utf-8", buffering=1)
    log.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} — início =====\n")
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log
    faulthandler.enable(file=open(pasta / "falhas.log", "a", encoding="utf-8"), all_threads=True)

    def registrar(tipo, valor, tb, onde="thread principal"):
        log.write(f"[{datetime.now():%H:%M:%S}] Erro não tratado ({onde}):\n")
        log.write("".join(traceback.format_exception(tipo, valor, tb)))

    sys.excepthook = registrar
    threading.excepthook = lambda a: registrar(a.exc_type, a.exc_value, a.exc_traceback, f"thread {a.thread.name}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        sys.exit(cli(sys.argv[2:]))
    preparar_registro()
    from gerador.gui import main
    main()
