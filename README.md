# Plataforma da Coordenação de Curso (Etec)

Ambiente web para a coordenação de cursos técnicos acompanhar as metas do Projeto de
Coordenação, começando pela **frequência e Busca Ativa** (Meta 1 – Permanência).
Feito para rodar **no servidor da própria Etec** (dados de alunos menores não saem da escola)
e já preparado para **vários cursos**: cada coordenador só vê o próprio curso.

## O que o MVP faz

- **Importa as exportações do NSA** (`.xlsx`), reconhecendo curso e turma pelo cabeçalho:
  - *Relação de Faltas* (totais por aluno: aulas, faltas, % e data de matrícula);
  - *Relação diária de Faltas* (`rptFaltasDiariasTurma`: faltas por dia e componente).
  Pela tela (vários arquivos de uma vez) ou pela pasta de entradas (`importar_nsa`).
  O mesmo arquivo importado duas vezes não duplica nada.
- **Alertas automáticos**: frequência abaixo de 80% e 3+ dias letivos seguidos sem comparecer
  (dias em que faltou a todas as aulas que teve). Os alertas se encerram sozinhos quando a
  situação melhora na exportação seguinte.
- **Busca Ativa**: mensagem sugerida com link para WhatsApp/e-mail (o envio é sempre feito por
  uma pessoa), registro do contato e prazo de 48 h destacado em vermelho.
- **Painel** por curso: permanência (meta 92%), frequência média, alunos abaixo do mínimo,
  alertas abertos/atrasados e tabela por turma; página da turma com gráfico de distribuição;
  página do aluno com últimos dias letivos, frequência por componente e histórico de contatos.
- **Menções (Meta 2)**: fontes aceitas na tela Importar NSA, todas reconhecidas pelo cabeçalho:
  *Lista de Menções* (`.xlsx`, por aluno, fonte principal, sem OCR), PDF “RESULTADO FINAL” (leitura por OCR,
  alternativa) e *Menções entregues* (`rptMencoesEntregues.xlsx`, só totais por componente, usado para conferir).
  Risco de Progressão Parcial (1–3 I) e reprovação (4+ I), junto com as faltas nos alertas, no painel e na mensagem
  às famílias. Relatório da turma em Excel, PDF e “ver na tela” (RM por padrão). Importações de bimestres antigos
  não alertam por aluno que saiu/entrou depois; “Está tudo certo” marca a conferência.
- **Vários coordenadores**: cadastro com aprovação do administrador, importação cria/vincula o curso (ver abaixo).

- **Perfis**: coordenador (importa e gerencia o curso), leitor (direção/OE: vê e registra
  Busca Ativa), administrador (todos os cursos). Login obrigatório em todas as páginas,
  sessão expira, **registro de auditoria** de quem consultou cada aluno.
- Instalável no celular como app (PWA básico, sem guardar dados no aparelho).

## Instalação no servidor Windows

Pré-requisito: Python 3.12 ou mais novo (marcar “Add to PATH” no instalador).

1. Copie esta pasta para o servidor (ex.: `D:\plataforma-coordenacao`).
2. Rode `instalar.bat`. Ele cria o ambiente, o banco e pede o usuário administrador.
3. Edite o `.env`: cole a `SECRET_KEY` gerada e ponha em `ALLOWED_HOSTS` e
   `CSRF_TRUSTED_ORIGINS` o nome/IP do servidor na rede da escola.
4. Rode `iniciar.bat` e acesse `http://<servidor>:8000` de qualquer computador da rede.
   (Libere a porta 8000 no Firewall do Windows só para a rede interna.)
5. Para iniciar junto com o Windows: Agendador de Tarefas › Criar tarefa › “Ao iniciar o sistema”
   › Ação: `iniciar.bat`.

### Rotina automática (substitui o Power Automate)

Agende `rotina_diaria.bat` (ex.: seg e qui, 7h). Ele importa tudo que estiver na pasta
`01_Entradas` e faz backup do banco mantendo 30 cópias. Ajuste as pastas dentro do arquivo.

### Primeiro uso

1. Entre em **Administração › Cursos** e cadastre o curso com o texto da habilitação exatamente
   como aparece no NSA (ex.: `DESENVOLVIMENTO DE SISTEMAS - MTEC - AMS - ANP`) e escolha os
   coordenadores. (O administrador também pode só importar: o curso é criado sozinho.)
2. **Importar NSA** › selecione as exportações das turmas.
3. Em **Administração › Alunos**, preencha telefone/e-mail do responsável e a situação
   (transferido, evadido...) para a permanência e os links de contato ficarem corretos.

## Deploy no Coolify (servidor da Etec)

1. No Coolify: **+ New › Private Repository (GitHub App)** e escolha este repositório,
   branch `main`. Build Pack: **Dockerfile**. Porta exposta: **8000**.
2. **Storages**: crie um volume persistente montado em `/app/dados` (é onde fica o banco;
   sem isso os dados somem a cada deploy).
3. **Environment variables**: `ALLOWED_HOSTS` (domínio do app + `127.0.0.1` para o healthcheck),
   `CSRF_TRUSTED_ORIGINS=http(s)://<domínio>` e `HTTPS=1` se o domínio tiver HTTPS.
   A `SECRET_KEY` é gerada sozinha e guardada no volume (ou defina a sua).
4. Depois do primeiro deploy, abra **Logs** da aplicação no Coolify, copie o
   **CÓDIGO DE PRIMEIRO ACESSO** e acesse `/primeiro-acesso/` para criar o administrador
   (a tela só funciona enquanto não houver nenhum usuário).
5. Defina o domínio (interno da Etec, de preferência) e clique em **Deploy**.
6. Backup: agende no Coolify um *Scheduled Task* com
   `python manage.py backup /app/dados/backups --manter 30` e copie a pasta para fora do servidor.

## Cadastro de coordenadores (autônomo)

- Qualquer coordenador abre `/cadastre-se/`, informa nome, e-mail `@cps.sp.gov.br` (variável `CADASTRO_DOMINIOS`), curso, usuário e **a própria senha**. A conta nasce pendente e não entra.
- O administrador abre **Usuários** no menu e aprova com um clique (marcando "pode criar curso"); ele nunca vê nem define a senha.
- Na primeira importação do NSA o coordenador aprovado cria o curso e fica vinculado a ele; cada um só vê os seus cursos.
- Esqueci a senha (sem e-mail no servidor): a pessoa pede em `/contas/esqueci-a-senha/`, o admin gera um link (vale 1 dia) em Usuários e o envia.

## Para desenvolvedores

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
DEBUG=1 python manage.py migrate
DEBUG=1 python manage.py createsuperuser
DEBUG=1 python manage.py runserver
python manage.py test        # testes usam só dados fictícios
```

Estrutura: `escola` (cursos, turmas, alunos, acesso por curso, auditoria), `frequencia`
(leitura do NSA em `frequencia/nsa.py`, importação, alertas), `buscaativa` (contatos e mensagens).

## LGPD – regras do projeto

- Nenhum dado real de aluno no repositório (o `.gitignore` bloqueia banco, planilhas e PDFs).
  Testes usam planilhas fictícias geradas em `frequencia/tests/fabrica.py`.
- Os arquivos enviados são lidos e descartados; só os dados necessários vão para o banco.
- Acesso externo à rede da escola só com HTTPS e túnel privado (ex.: Tailscale ou
  Cloudflare Tunnel com Access), nunca abrindo porta no roteador.
- Hospedagem em nuvem só com autorização formal da direção/CPS.

## Próximas fases

2. Menções e BNCC (Resultados do NSA) · Pendências NSA dos docentes (diários, PTD, Anexo IV)
3. Mentoria/ACP EtecCoWorking · Cronograma e lembretes (.ics) · Evidências e geração do relatório
4. Acesso de docentes e OE, 2FA, TCC e visitas técnicas, app instalável completo

## Virada de ano e arquivamento
- Ao importar o primeiro arquivo de um ano letivo novo, as turmas do ano anterior são **arquivadas automaticamente** (somente consulta; nada é apagado). Alertas abertos são encerrados e, na série final, os alunos ativos viram "Concluído".
- Turmas arquivadas: menu "Turmas arquivadas" (consulta; o coordenador pode reabrir). Também dá para arquivar manualmente na página da turma.
- O mesmo aluno é ligado entre séries pelo RM ("Trajetória no curso" na página do aluno).

## Relatório de evidência da Busca Ativa
- Alertas e Busca Ativa › "Relatório de evidência": por curso/turma e período, em tela, PDF ou Excel. Versão só RM (sem nomes e sem anotações) para anexar ao relatório; versão interna com nomes. Cada emissão é auditada.
