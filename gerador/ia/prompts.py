"""Instruções enviadas à IA. Ficam em um só lugar para ajustar o padrão da TID com facilidade."""
import json

PADRAO_TID = """
Padrão de abertura de serviço da TID (campo "Solicitante" da aba Descrição do sistema interno):
- Propósito: uma frase com o objetivo do serviço, começando por verbo no infinitivo.
- Solicitante: nome de quem pediu (use o informado pelo usuário; se não houver, "[informar]").
- Caminho: o caminho de menus no sistema, separado por " > " (ex.: Financeiro > Conciliação Bancária > Movimentos > Créditos/Entradas Diversos na Conta).
- Descrição: o que deve ser feito, em 1 a 4 frases objetivas.
- Tem anexo?: "Detalhamento." (a especificação em Word é sempre anexada).
"""

REGRAS_GERAIS = """
Regras:
- Escreva em português do Brasil, de forma objetiva, como um analista de sistemas.
- Baseie-se SOMENTE no que foi dito no vídeo e no que aparece nas telas. Não invente regras.
  Quando algo importante não estiver claro (valores limite, se vale para inclusão e alteração,
  permissões, parâmetros, mensagens), registre como pergunta em "perguntas", com uma sugestão
  de resposta provável.
- Nomes de telas, campos, botões e menus devem ser escritos exatamente como aparecem nas telas.
- "passos": descreva o caminho até o ponto da alteração, um passo por tela relevante, e associe
  a cada passo a melhor tela (figura). Use 3 a 6 figuras no total. Em cada figura:
  * "recorte": a região que interessa (normalmente a janela em uso, sem área de trabalho/barra de tarefas);
  * "destaques": 1 a 3 retângulos justos em volta do menu/botão/campo a que o passo se refere.
  As coordenadas são em pixels da tela original. Use a régua desenhada nas imagens da pasta
  telas_grade (linhas vermelhas = x, linhas azuis = y, a cada 100 px) para medir.
- "regras": regras de negócio numeradas RN01, RN02...
- "criterios": critérios de aceite no formato Dado/Quando/Então, numerados CA01, CA02...
  Cubra o caminho feliz, o bloqueio/erro e cancelamento quando fizer sentido.
- "casos_teste": casos de teste numerados CT01, CT02... com passos executáveis por um testador,
  resultado esperado verificável e a referência (CAxx, ou Pxx quando depender de uma pergunta).
  Inclua testes de limite e pelo menos um de regressão do que já funcionava.
- "perguntas": numeradas P01, P02... no máximo 8, só o que realmente muda a implementação ou os testes.
"""


def analise_inicial(nome: str, solicitante: str, transcricao: str, telas: list[dict]) -> str:
    lista = "\n".join(f"- telas_grade/{t['arquivo']} (instante {t['tempo']:.1f}s, {t['largura']}x{t['altura']} px)"
                      for t in telas)
    return f"""Você é analista de sistemas da TID Software. Um colaborador gravou um vídeo explicando
um serviço (alteração ou nova funcionalidade) no sistema SCI. Sua tarefa é entender o serviço
e preparar a especificação.

Nome dado ao serviço: {nome}
Solicitante informado: {solicitante or "[não informado]"}

Transcrição do áudio do vídeo (com tempos):
{transcricao}

Telas capturadas do vídeo, em ordem. Abra TODAS com a ferramenta Read antes de responder:
{lista}
{PADRAO_TID}
{REGRAS_GERAIS}
Nesta primeira análise, "decisoes" deve ser uma lista vazia.
Responda apenas com o JSON no formato pedido."""


CAMPOS_ABERTURA = (("proposito", "Propósito"), ("solicitante", "Solicitante"), ("caminho", "Caminho"),
                   ("descricao", "Descrição"), ("tem_anexo", "Tem anexo?"), ("cliente", "Cliente"), ("app", "App."))

FIDELIDADE_CHAMADO = """
FIDELIDADE AO CHAMADO (regra mais importante):
- O chamado já define o serviço: a equipe de solicitações fechou com o cliente o que deve ser feito.
  Especifique exatamente isso. NÃO acrescente funcionalidades, restrições, validações, permissões,
  situações de registro, telas, campos, exceções, critérios de desempate ou detalhes técnicos que o
  chamado não mencione, mesmo que pareçam boas práticas.
- Use as palavras do chamado: nomes de telas, campos, botões, menus, cliente e caminho exatamente
  como estão escritos nele (ou nas imagens anexadas). Não troque termos nem complete caminhos
  (ex.: se o caminho termina em "Incluir", não escreva "Incluir/Alterar").
- Quando a TID propôs uma solução e o cliente aceitou, a solução aceita é o serviço; o pedido original
  entra só como contexto.
- Regras de negócio: cada regra deve corresponder a algo dito no chamado. Critérios de aceite e casos
  de teste: cubra o que o chamado pede e o comportamento combinado, e um teste de regressão do fluxo
  atual citado no chamado. Não crie critérios nem testes para comportamentos que o chamado não define.
- Contexto, situação atual e situação desejada: escritos a partir do texto do chamado, sem suposições.
"""

MODO_FIEL = """
MODO: FIEL AO CHAMADO (sugestões da IA desligadas)
- Não faça perguntas: "perguntas" deve ser uma lista vazia.
- Não sugira nada além do que está no chamado. O que o chamado não define simplesmente não entra.
"""

MODO_SUGESTOES = """
MODO: SUGESTÕES DA IA ATIVADAS
- A abertura, as regras de negócio e a solução continuam fiéis ao chamado (regras acima).
- Além disso, aponte pontos pertinentes que o chamado não cobre e que afetam a implementação ou os testes:
  * em "perguntas" (no máximo 8, com uma sugestão de resposta provável em "sugestao"): lacunas como
    identificação de registros, inclusão x alteração, exceções, limites, permissões, mensagens;
  * em "casos_teste": cenários de exceção e de limite relevantes, com o texto "(sugestão da IA)" no
    início do campo "cenario" e referência à pergunta correspondente (Pxx) quando depender dela.
- Não transforme suposições em regras de negócio: o que não está no chamado vai como pergunta.
"""


def analise_chamado(nome: str, solicitante: str, numero: str, texto_chamado: str, imagens: list[dict],
                    campos: dict | None = None, sugestoes: bool = False) -> str:
    lista = "\n".join(f"- telas_grade/{i['arquivo']} ({i['largura']}x{i['altura']} px, anexada em: {i['evento']})"
                      for i in imagens) or "(o chamado não tem imagens)"
    campos = campos or {}
    rascunho = "\n".join(f"- {rot}: {campos[ch]}" for ch, rot in CAMPOS_ABERTURA if campos.get(ch))
    rascunho = (f"""
Rascunho de abertura registrado no chamado. Copie LITERALMENTE estes valores para a abertura
(Propósito, Solicitante, Caminho, Descrição e Tem anexo?, quando presentes), sem reescrever:
{rascunho}
""" if rascunho else "")
    return f"""Você é analista de sistemas da TID Software. A equipe de solicitações atendeu um chamado
de cliente sobre o sistema SCI e precisa abrir o serviço para o desenvolvimento. Sua tarefa é
transformar o chamado na especificação do serviço, de forma fiel ao que está registrado nele.

Nome dado ao serviço: {nome}
Número do chamado: {numero or "[não identificado]"}
Solicitante informado no programa: {solicitante or "[não informado]"}
{FIDELIDADE_CHAMADO}{MODO_SUGESTOES if sugestoes else MODO_FIEL}
Sobre o histórico abaixo:
- Cada evento é uma mensagem ou registro do chamado: "Comentário" (nota interna da equipe TID),
  "Resposta enviada" (TID para o cliente), "Resposta do solicitante" (cliente para a TID),
  mudanças de situação etc.
- A ordem dos eventos NÃO é garantidamente cronológica. Use o conteúdo e as datas citadas
  (ex.: "Em 9 de nov. de 2026 … escreveu:") para entender a sequência da conversa.
- Se o programa informou um solicitante, ele prevalece sobre o do chamado.
{rascunho}
Histórico do chamado:
{texto_chamado}

Imagens anexadas ao chamado (capturas de tela, planilhas…). Abra TODAS com a ferramenta Read antes de responder:
{lista}
{PADRAO_TID}
Formato:
- Escreva em português do Brasil, de forma objetiva.
- "passos": o caminho até o ponto da alteração, como descrito no chamado, associando a cada passo a
  imagem do chamado que o mostra (campo "tela" = nome do arquivo, ex.: imagem_01.png). Use só as
  imagens que ajudam; podem ser menos de 3. Se a imagem já estiver recortada e destacada, use
  "recorte": null e "destaques": []; senão, destaque (em pixels da imagem original, medindo pela régua
  vermelha/azul a cada 100 px) o botão/campo citado no chamado.
- "regras": RN01, RN02…; "criterios": Dado/Quando/Então, CA01…; "casos_teste": CT01… com passos
  executáveis, resultado esperado verificável e referência (CAxx).
- "decisoes": o que foi combinado com o cliente no chamado (proposta/pergunta e a resposta dele,
  citando quem respondeu).
- "perguntas": conforme o MODO acima.
Responda apenas com o JSON no formato pedido."""


FIDELIDADE_DOCUMENTO = """
FIDELIDADE AO DOCUMENTO (regra mais importante):
- O documento já descreve as alterações necessárias: ele é a definição do serviço. Especifique
  exatamente o que está nele. NÃO acrescente funcionalidades, restrições, validações, permissões,
  telas, campos, exceções ou detalhes técnicos que o documento não mencione.
- Use as palavras do documento: nomes de telas, campos, botões, menus, cliente e caminho exatamente
  como estão escritos nele (ou nas imagens). Não troque termos nem complete caminhos.
- Regras de negócio: cada regra deve corresponder a algo escrito no documento. Critérios de aceite e
  casos de teste: cubra o que o documento pede e um teste de regressão do fluxo atual citado nele.
- Contexto, situação atual e situação desejada: escritos a partir do documento, sem suposições.
- As imagens do documento são as figuras da especificação: aproveite-as nos passos, na ordem em que
  aparecem, sempre que ilustrarem o passo.
"""


def analise_documento(nome: str, solicitante: str, nome_arquivo: str, texto: str, imagens: list[dict],
                      campos: dict | None = None, sugestoes: bool = False, digitalizado: bool = False) -> str:
    lista = "\n".join(f"- telas_grade/{i['arquivo']} ({i['largura']}x{i['altura']} px, em: {i['evento']})"
                      for i in imagens) or "(o documento não tem imagens)"
    campos = campos or {}
    rascunho = "\n".join(f"- {rot}: {campos[ch]}" for ch, rot in CAMPOS_ABERTURA if campos.get(ch))
    rascunho = (f"""
Rascunho de abertura escrito no documento. Copie LITERALMENTE estes valores para a abertura
(Propósito, Solicitante, Caminho, Descrição e Tem anexo?, quando presentes), sem reescrever:
{rascunho}
""" if rascunho else "")
    modo = (MODO_SUGESTOES if sugestoes else MODO_FIEL).replace("chamado", "documento").replace("CHAMADO", "DOCUMENTO")
    aviso_digital = ("\nO PDF é digitalizado (sem texto): o conteúdo está nas imagens das páginas "
                     "(pagina_NN.png). Leia-as com atenção; as figuras podem ser recortes dessas páginas.\n"
                     if digitalizado else "")
    return f"""Você é analista de sistemas da TID Software. A equipe recebeu um documento pronto (Word ou PDF)
com as alterações necessárias no sistema SCI e precisa abrir o serviço para o desenvolvimento.
Sua tarefa é transformar esse documento na especificação do serviço, de forma fiel ao que está nele.

Nome dado ao serviço: {nome}
Arquivo: {nome_arquivo}
Solicitante informado no programa: {solicitante or "[não informado]"}
{FIDELIDADE_DOCUMENTO}{modo}{rascunho}{aviso_digital}
Texto do documento, na ordem em que aparece (títulos com #, listas com -, tabelas com |;
"[imagem anexada: …]" marca onde cada imagem está):
{texto}

Imagens do documento. Abra TODAS com a ferramenta Read antes de responder:
{lista}
{PADRAO_TID}
Formato:
- Escreva em português do Brasil, de forma objetiva.
- "passos": o caminho até o ponto da alteração, como descrito no documento, associando a cada passo
  a imagem do documento que o mostra (campo "tela" = nome do arquivo, ex.: imagem_01.png). Se a imagem
  já estiver recortada e destacada, use "recorte": null e "destaques": []; senão, destaque (em pixels
  da imagem original, medindo pela régua vermelha/azul a cada 100 px) o botão/campo citado.
- "regras": RN01…; "criterios": Dado/Quando/Então, CA01…; "casos_teste": CT01… com passos executáveis,
  resultado esperado verificável e referência (CAxx).
- "decisoes": decisões que o próprio documento registra (se houver); senão, lista vazia.
- "perguntas": conforme o MODO acima.
Responda apenas com o JSON no formato pedido."""


def analise_final(analise: dict, respostas: list[dict], solicitante: str, fonte_chamado: bool = False,
                  fonte_documento: bool = False) -> str:
    resp = "\n".join(f"- {r['id']}: {r['pergunta']}\n  Resposta: {r['resposta']}" for r in respostas)
    return f"""Você é analista de sistemas da TID Software. Abaixo está a análise inicial de um
serviço e as respostas do solicitante para as perguntas que ficaram em aberto.

Atualize a análise incorporando as respostas:
- ajuste abertura, regras, critérios de aceite e casos de teste de acordo com cada resposta;
- casos de teste que dependiam de uma pergunta devem passar a ter resultado esperado definido
  e referência ao critério correspondente;
- registre cada pergunta e resposta em "decisoes" (texto da pergunta e resposta resumida);
- "perguntas" deve ficar vazia;
- mantenha as figuras (tela, recorte, destaques) como estão, a não ser que uma resposta mude o passo;
- solicitante: {solicitante or "[informar]"}.
{FIDELIDADE_CHAMADO if fonte_chamado else ""}{FIDELIDADE_DOCUMENTO if fonte_documento else ""}
Se uma resposta estiver vazia ou disser "não sei", mantenha o comportamento sugerido e
deixe isso claro na decisão.
{PADRAO_TID}

Análise inicial (JSON):
{json.dumps(analise, ensure_ascii=False, indent=1)}

Respostas:
{resp}

Responda apenas com o JSON atualizado no formato pedido."""


# ------------------------------------------------------------------ refazer uma análise
INSTRUCOES_REFAZER = """
INSTRUÇÕES DO USUÁRIO PARA ESTA NOVA VERSÃO (têm prioridade sobre o resto, exceto inventar o que a fonte não diz):
{instrucoes}
"""

RESUMO_MUDANCAS = """
"resumo_mudancas": descreva o que mudou em relação à versão anterior, em até 6 linhas curtas começando
com "- " (ex.: "- Removida a RN04 (desempate por sequência)", "- Incluídos CT08 e CT09 de cancelamento").
Cite os IDs (RNxx, CAxx, CTxx) quando ajudar. Se algo pedido não pôde ser feito, diga por quê.
"""


def _resumo_versao(an: dict) -> dict:
    """Versão anterior reduzida ao essencial, para comparar sem repetir o JSON inteiro."""
    return {
        "titulo": an.get("titulo"), "abertura": an.get("abertura"),
        "regras": an.get("regras"),
        "criterios": [{"id": c["id"], "titulo": c["titulo"]} for c in an.get("criterios", [])],
        "casos_teste": [{"id": c["id"], "cenario": c["cenario"]} for c in an.get("casos_teste", [])],
        "passos": [p.get("texto") for p in an.get("passos", [])],
    }


def bloco_refazer(instrucoes: str, anterior: dict | None) -> str:
    """Acrescentado ao prompt da análise quando o usuário pede para refazer do zero."""
    ant = (f"\nVersão anterior (só para comparar e escrever o resumo de mudanças; NÃO a copie, refaça a "
           f"análise a partir da fonte):\n{json.dumps(_resumo_versao(anterior), ensure_ascii=False, indent=1)}\n"
           if anterior else "")
    return (INSTRUCOES_REFAZER.format(instrucoes=instrucoes.strip()) + ant + RESUMO_MUDANCAS
            + "\nResponda apenas com o JSON no formato pedido (inclui \"resumo_mudancas\").")


def ajuste(analise: dict, instrucoes: str, telas: list[dict], solicitante: str,
           fonte_chamado: bool = False, fonte_documento: bool = False) -> str:
    """Ajusta a especificação atual seguindo as instruções, mudando só o que foi pedido."""
    lista = "\n".join(f"- telas_grade/{t['arquivo']}" for t in telas) or "(sem telas)"
    fidelidade = (FIDELIDADE_CHAMADO if fonte_chamado else "") + (FIDELIDADE_DOCUMENTO if fonte_documento else "")
    return f"""Você é analista de sistemas da TID Software. Abaixo está a especificação atual de um serviço
(JSON) e instruções do usuário para ajustá-la.

Como ajustar:
- Aplique as instruções. Altere SOMENTE o que for pedido ou o que decorrer diretamente disso
  (ex.: removeu uma regra → ajuste os critérios e testes que dependiam dela).
- Todo o resto deve ficar igual: mesmo texto, mesmos IDs, mesmas figuras (tela, recorte e destaques).
  Renumere IDs apenas se itens forem incluídos ou removidos.
- "perguntas" deve ficar vazia; mantenha "decisoes" e acrescente uma decisão se a instrução registrar uma.
- Solicitante: {solicitante or "[informar]"}.
- Se a instrução tratar de uma figura (destaque, recorte, trocar a tela), as telas disponíveis estão
  listadas abaixo (abra com a ferramenta Read as que precisar; pixels da imagem original, régua a cada 100 px):
{lista}
{fidelidade}{INSTRUCOES_REFAZER.format(instrucoes=instrucoes.strip())}
Especificação atual (JSON):
{json.dumps(analise, ensure_ascii=False, indent=1)}
{RESUMO_MUDANCAS}
{PADRAO_TID}
Responda apenas com o JSON completo e atualizado no formato pedido (inclui "resumo_mudancas")."""


# ------------------------------------------------------------------ várias fontes
PRIORIDADE_FONTES = """
VÁRIAS FONTES — REGRA DE PRIORIDADE:
- O chamado e o documento DEFINEM o serviço: o que fazer, a solução combinada e as regras.
- O vídeo COMPLEMENTA: explicação, caminho nas telas e as figuras. Use o vídeo para detalhar e ilustrar
  o que a definição diz; não transforme em regra algo que só o vídeo sugere e que a definição não cobre,
  a não ser que não exista chamado nem documento entre as fontes.
- CONTRADIÇÃO entre fontes (ex.: o documento diz "só na inclusão" e o vídeo mostra também a alteração):
  NÃO escolha sozinho. Registre em "perguntas", citando as fontes envolvidas no campo "motivo", e use
  como "sugestao" o que diz o chamado/documento.
- As figuras podem vir de qualquer fonte (o prefixo f1_, f2_… do nome do arquivo indica a fonte).
"""

FIDELIDADE_FONTES = """
FIDELIDADE ÀS FONTES:
- Especifique o que as fontes dizem. NÃO acrescente funcionalidades, restrições, validações, permissões,
  telas, campos ou detalhes técnicos que nenhuma fonte mencione.
- Use as palavras das fontes (nomes de telas, campos, botões, menus, cliente e caminho) sem trocar termos
  nem completar caminhos.
- Quando a TID propôs uma solução e o cliente aceitou (no chamado), a solução aceita é o serviço.
"""

MODO_FIEL_MULTI = """
MODO: FIEL ÀS FONTES (sugestões da IA desligadas)
- Em "perguntas", registre SOMENTE contradições entre as fontes. Nenhuma outra pergunta ou sugestão.
"""


def _regras_multiplas(tem_definicao: bool) -> str:
    r = REGRAS_GERAIS.replace("dito no vídeo", "registrado nas fontes")
    if tem_definicao:
        # Com chamado/documento, as perguntas seguem só o MODO (fiel: apenas contradições).
        r = r.replace("""  Quando algo importante não estiver claro (valores limite, se vale para inclusão e alteração,
  permissões, parâmetros, mensagens), registre como pergunta em "perguntas", com uma sugestão
  de resposta provável.""", "")
        r = r.replace('- "perguntas": numeradas P01, P02... no máximo 8, só o que realmente muda a implementação ou os testes.',
                      '- "perguntas": numeradas P01, P02…, conforme o MODO acima.')
        r = r.replace("Inclua testes de limite e pelo menos um de regressão do que já funcionava.",
                      "Inclua um teste de regressão do que já funcionava.")
    return r


def analise_multipla(nome: str, solicitante: str, secoes: list[dict], telas: list[dict],
                     campos: dict | None = None, sugestoes: bool = False) -> str:
    tem_definicao = any(s["define"] for s in secoes)
    campos = campos or {}
    rascunho = "\n".join(f"- {rot}: {campos[ch]}" for ch, rot in CAMPOS_ABERTURA if campos.get(ch))
    rascunho = (f"""
Rascunho de abertura escrito no chamado/documento. Copie LITERALMENTE estes valores para a abertura
(Propósito, Solicitante, Caminho, Descrição e Tem anexo?, quando presentes), sem reescrever:
{rascunho}
""" if rascunho else "")
    if tem_definicao:
        modo = FIDELIDADE_FONTES + (MODO_SUGESTOES.replace("chamado", "chamado/documento") if sugestoes else MODO_FIEL_MULTI)
    else:
        modo = ""          # só vídeos: mesmas regras de um serviço de vídeo
    blocos = "\n\n".join(
        f"## {s['rotulo']}{'  [DEFINE O SERVIÇO]' if s['define'] else '  [COMPLEMENTA]'}\n{s['texto']}"
        for s in secoes)
    lista = "\n".join(f"- telas_grade/{t['arquivo']} ({t['largura']}x{t['altura']} px, {t.get('evento', '')})"
                      for t in telas) or "(sem telas)"
    return f"""Você é analista de sistemas da TID Software. Um serviço (alteração ou nova funcionalidade) no
sistema SCI foi descrito em VÁRIAS FONTES, listadas abaixo. Sua tarefa é juntar as fontes numa única
especificação do serviço.

Nome dado ao serviço: {nome}
Solicitante informado no programa: {solicitante or "[não informado]"}
{PRIORIDADE_FONTES}{modo}{rascunho}
Fontes:

{blocos}

Telas e imagens de todas as fontes. Abra TODAS com a ferramenta Read antes de responder:
{lista}
{PADRAO_TID}
{_regras_multiplas(tem_definicao)}
"decisoes": registre o que o chamado mostra como combinado com o cliente (se houver).
Responda apenas com o JSON no formato pedido."""
