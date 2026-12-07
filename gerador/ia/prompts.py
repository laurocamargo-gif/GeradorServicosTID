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
