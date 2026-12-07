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


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        sys.exit(cli(sys.argv[2:]))
    from gerador.gui import main
    main()
