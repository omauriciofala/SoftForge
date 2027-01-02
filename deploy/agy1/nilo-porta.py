#!/usr/bin/python3 -I
"""Porta do Nilo: única coisa que a chave SSH dele executa na produção (agy1).

O sshd chama /usr/local/sbin/nilo-porta (command= no authorized_keys). Essa cópia é fixa: ela cuida de `atualizar`
e passa os outros pedidos à versão em uso, em ~/.local/lib/nilo. Assim, uma versão com defeito ainda pode ser trocada.

  estado                      versão no ar e commit publicado
  publicar <commit> simular   mostra o que sairia, sem alterar nada
  publicar <commit>           publica a master do SoftForge, só se ela for exatamente esse commit
  publicar-satelite <satélite> <commit> [simular]   publica só esse satélite, e só um merge feito por Maurício;
                              aceita rdo, conversa, valedasmesas-site e valedasmesas-app
  desativar <e-mail>          bloqueia o login de um cadastro, sem apagar
  reativar <e-mail>           desfaz
  executar-em <projeto> <servidor|nenhum>   indica o servidor de execução das tarefas de um projeto
  criar-nilo                  cria o usuário do Nilo no SoftForge, só com o Agêntico sem o Console; a senha chega pela entrada padrão
  acesso-nilo                 põe os módulos do usuário do Nilo iguais à lista daqui, e não mexe em mais nada
  acertar-listas-2812 [simular]   acerto único das listas de presença de 28/12/2026 do Vale das Mesas
  atualizar <commit>          troca este programa pelo da master, só se Maurício fez o merge daquele commit

Publicar, desativar, indicar servidor e acertar listas dependem da ordem de Maurício em cada caso.
"""
import datetime, fcntl, json, os, pathlib, re, shlex, subprocess, sys, syslog, tempfile, time, urllib.request

PROD = "/var/www/sf.redepronta.com"
API = "softforge-prod-api"
POSTGRES = "softforge-prod-postgres"
SAUDE = "https://sf.redepronta.com/health"
REPO = "https://api.github.com/repos/omauriciofala/SoftForge"
CHECKS = REPO + "/commits/{}/check-runs?per_page=100"
CODIGO = "https://raw.githubusercontent.com/omauriciofala/SoftForge/{}/deploy/agy1/nilo-porta.py"
MANTENEDOR = "omauriciofala"
SATELITES = ("rdo", "conversa", "valedasmesas-site", "valedasmesas-app")
EM_USO = pathlib.Path.home() / ".local/lib/nilo/nilo-porta.py"
PASTA = pathlib.Path.home() / ".local/state/nilo"
COMMIT = re.compile(r"[0-9a-f]{40}")
EMAIL = re.compile(r"[a-z0-9][a-z0-9._+-]{0,80}@[a-z0-9][a-z0-9.-]{0,80}\.[a-z]{2,20}")
PROJETO = re.compile(r"[a-z0-9][a-z0-9-]{0,89}")
SERVIDOR = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
SENHA = re.compile(r"[A-Za-z0-9_-]{32,72}")

# Roda dentro do contêiner da API. Recebe a ação e o e-mail como argumentos, nunca como código.
CADASTRO = r'''
import asyncio, sys
from sqlalchemy import text
from src.core.database import AsyncSessionLocal
acao, email = sys.argv[1:3]
ativar = acao == "reativar"
async def main():
    async with AsyncSessionLocal() as s:
        # Trava os administradores para dois pedidos juntos não desativarem os dois últimos.
        await s.execute(text("select id from users where is_superuser order by id for update"))
        u = (await s.execute(text("select id, is_active, is_superuser from users where email = :e for update"), {"e": email})).first()
        if not u:
            return "RECUSADO: cadastro não encontrado."
        if u.is_active == ativar:
            return "NADA A FAZER: o cadastro já está " + ("ativo." if ativar else "desativado.")
        if not ativar:
            conta = lambda q: s.scalar(text("select count(*) from " + q), {"i": u.id})
            if await conta("workspaces where owner_id = :i"):
                return "RECUSADO: há empresa no nome deste cadastro."
            if await conta("oauth_accounts where user_id = :i"):
                return "RECUSADO: há uma conta Google ou GitHub vinculada a este cadastro."
            if await conta("api_keys where user_id = :i and not is_revoked"):
                return "RECUSADO: há chave de API ativa neste cadastro."
            if u.is_superuser and not await conta("users where is_superuser and is_active and hashed_password is not null and id <> :i"):
                return "RECUSADO: não sobraria outro administrador ativo."
        await s.execute(text("update users set is_active = :a, updated_at = now() where id = :i"), {"a": ativar, "i": u.id})
        await s.execute(text("insert into audit_logs (id, action, resource_type, resource_id, user_email, user_agent, created_at, updated_at) values (gen_random_uuid(), :a, 'user', :r, 'nilo@agy0', 'nilo-porta', now(), now())"), {"a": "user." + acao, "r": str(u.id)})
        await s.commit()
        return "FEITO: cadastro " + ("reativado." if ativar else "desativado. Nada foi apagado.")
r = asyncio.run(main())
print(r)
sys.exit(3 if r.startswith("RECUSADO") else 0)
'''

# Mesma forma: o projeto e o servidor chegam como argumentos.
SERVIDOR_DO_PROJETO = r'''
import asyncio, sys
from sqlalchemy import text
from src.core.database import AsyncSessionLocal
slug, servidor = sys.argv[1:3]
novo = None if servidor == "nenhum" else servidor
async def main():
    async with AsyncSessionLocal() as s:
        achados = (await s.execute(text("select id, workspace_id, execution_host from projects where slug = :s for update"), {"s": slug})).all()
        if len(achados) != 1:
            return "RECUSADO: " + ("projeto não encontrado." if not achados else "há mais de um projeto com esse nome.")
        p = achados[0]
        if p.execution_host == novo:
            return "NADA A FAZER: o projeto já está assim."
        await s.execute(text("update projects set execution_host = :h, updated_at = now() where id = :i"), {"h": novo, "i": p.id})
        await s.execute(text("insert into audit_logs (id, workspace_id, action, resource_type, resource_id, user_email, user_agent, created_at, updated_at) values (gen_random_uuid(), :w, 'project.execution_host', 'project', :r, 'nilo@agy0', 'nilo-porta', now(), now())"), {"w": p.workspace_id, "r": str(p.id)})
        await s.commit()
        return f"FEITO: servidor de execução de {slug}: antes {p.execution_host or 'nenhum'}, agora {servidor}."
r = asyncio.run(main())
print(r)
sys.exit(3 if r.startswith("RECUSADO") else 0)
'''

# O usuário do Nilo é fixo: os dois programas abaixo só alcançam este.
DADOS_DO_NILO = r'''
EMAIL = "nilo@redepronta.com"
# O perfil Apenas Agêntico, sem o Console: AGENTICO_MODULES (apps/web/src/features/workspaces/accessScope.ts).
MODULOS = ["dev-tasks", "solicitations", "projects", "ai-assistants", "ai-prompts", "ai-providers", "ai-chat", "skills", "knowledge", "mcp"]
'''

# Só cria este usuário, com papel e módulos fixos. A senha chega pelo ambiente, para não aparecer em lista de processos.
USUARIO_DO_NILO = DADOS_DO_NILO + r'''
import asyncio, os, sys
from sqlalchemy import text
from src.core.database import AsyncSessionLocal
from src.core.discovery import iter_slice_modules
list(iter_slice_modules("models"))
from src.slices.workspaces.schemas import AddMemberRequest
from src.slices.workspaces.service import add_workspace_member
async def main():
    async with AsyncSessionLocal() as s:
        if await s.scalar(text("select 1 from users where lower(email) = :e"), {"e": EMAIL}):
            return "NADA A FAZER: o usuário do Nilo já existe. A senha não mudou."
        empresas = (await s.execute(text("select workspace_id from projects where slug = 'softforge'"))).scalars().all()
        if len(empresas) != 1:
            return "RECUSADO: não achei um único projeto softforge para saber a empresa."
        m = await add_workspace_member(s, empresas[0], AddMemberRequest(
            email=EMAIL, role="admin", allowed_modules=MODULOS, person_name="Nilo", initial_password=os.environ["SENHA_NILO"]))
        await s.execute(text("insert into audit_logs (id, workspace_id, action, resource_type, resource_id, user_email, user_agent, created_at, updated_at) values (gen_random_uuid(), :w, 'member.added', 'workspace_member', :r, 'nilo@agy0', 'nilo-porta', now(), now())"), {"w": empresas[0], "r": str(m.user_id)})
        await s.commit()
        return f"FEITO: usuário {EMAIL} criado, administrador só do Agêntico."
r = asyncio.run(main())
print(r)
sys.exit(3 if r.startswith("RECUSADO") else 0)
'''

# Só troca a lista de módulos desse usuário. Papel, senha e os outros usuários ficam como estão.
ACESSO_DO_NILO = DADOS_DO_NILO + r'''
import asyncio, json, sys
from sqlalchemy import text
from src.core.database import AsyncSessionLocal
async def main():
    async with AsyncSessionLocal() as s:
        u = (await s.execute(text("select id from users where lower(email) = :e for update"), {"e": EMAIL})).all()
        if len(u) != 1:
            return "RECUSADO: " + ("o usuário do Nilo não existe." if not u else "há mais de um cadastro com o e-mail do Nilo.")
        achados = (await s.execute(text("select id, workspace_id, user_id, role, cast(allowed_modules as text) as modulos from workspace_members where user_id = :i for update"), {"i": u[0].id})).all()
        if len(achados) != 1:
            return f"RECUSADO: o usuário do Nilo deveria ter uma única participação, e tem {len(achados)}."
        m = achados[0]
        if m.role.lower() == "owner" or await s.scalar(text("select count(*) from workspaces where owner_id = :i"), {"i": u[0].id}):
            return "RECUSADO: o usuário do Nilo é proprietário."
        if json.loads(m.modulos or "null") == MODULOS:
            return "NADA A FAZER: o acesso do Nilo já é esse."
        await s.execute(text("update workspace_members set allowed_modules = cast(:m as json), updated_at = now() where id = :i"), {"m": json.dumps(MODULOS), "i": m.id})
        await s.execute(text("insert into audit_logs (id, workspace_id, action, resource_type, resource_id, user_email, user_agent, created_at, updated_at) values (gen_random_uuid(), :w, 'member.modules', 'workspace_member', :r, 'nilo@agy0', 'nilo-porta', now(), now())"), {"w": m.workspace_id, "r": str(m.user_id)})
        await s.commit()
        return "FEITO: módulos do Nilo atualizados: " + ", ".join(MODULOS) + "."
r = asyncio.run(main())
print(r)
sys.exit(3 if r.startswith("RECUSADO") else 0)
'''

# Acerto único, com listas e quantidades fixas: se algo na produção não for o esperado, não altera nada.
# Simular faz as mesmas mudanças e as desfaz no fim. Sai do programa depois de usado.
ACERTO_DAS_LISTAS = r'''
import asyncio, sys
from sqlalchemy import text
from src.core.database import AsyncSessionLocal
simular = sys.argv[1] == "simular"
CERTA = "6a99c115-ebf5-4268-b1c8-2af13d55345a"      # on-line de 28/12, aberta no horário do encontro
REPETIDA = "7313a105-46b7-46e3-9c8f-ce83dd605601"   # on-line de 28/12, aberta às 7h22
ANTIGA = "01a21e9f-cf27-734f-82a3-72d5fda668d4"     # presencial de 27/11, que ficou aberta sem prazo
async def main():
    async with AsyncSessionLocal() as s:
        q = lambda sql, **v: s.execute(text(sql), v)
        linhas = (await q("select id::text, workspace_id, evento_id, recorrente, is_open, data_fim, data_referencia::text as dia from legendarios_presencas where id::text in (:c, :r, :a) for update", c=CERTA, r=REPETIDA, a=ANTIGA)).all()
        l = {x.id: x for x in linhas}
        if len(l) != 3:
            return "RECUSADO: não achei as três listas. O acerto já pode ter sido feito."
        certa, repetida, antiga = l[CERTA], l[REPETIDA], l[ANTIGA]
        ev = (await q("select recorrencia_duracao_minutos as minutos from legendarios_eventos where id = :e for update", e=certa.evento_id)).one()
        pessoas = lambda lista: q("select id, person_id, (created_at at time zone 'America/Sao_Paulo')::date::text as dia from legendarios_presencas_pessoas where presenca_id::text = :l for update", l=lista)
        c, r, a = [(await pessoas(x)).all() for x in (CERTA, REPETIDA, ANTIGA)]
        na_certa, na_repetida = {x.person_id for x in c}, {x.person_id for x in r}
        sobras = [x for x in a if x.dia == "2026-12-28"]
        print(f"Antes: on-line de 28/12 com {len(c)} e {len(r)} pessoas; presencial de 27/11 com {len(a)}, {len(sobras)} delas de 28/12; on-line com {ev.minutos} minutos.")
        esperado = (
            certa.dia == repetida.dia == "2026-12-28" and certa.evento_id == repetida.evento_id != antiga.evento_id
            and certa.workspace_id == repetida.workspace_id == antiga.workspace_id
            and not (certa.recorrente or repetida.recorrente or antiga.recorrente) and antiga.data_fim is None
            and (len(c), len(r), len(na_certa | na_repetida)) == (10, 13, 14) and (len(a), len(sobras)) == (20, 3)
            and {x.person_id for x in sobras} <= na_certa & na_repetida and ev.minutos == 120
        )
        if not esperado:
            return "RECUSADO: os dados não são os que Maurício aprovou. Nada foi alterado."
        for x in r:
            if x.person_id not in na_certa:
                await q("update legendarios_presencas_pessoas set presenca_id = cast(:l as uuid), updated_at = now() where id = :i", l=CERTA, i=x.id)
        await q("delete from legendarios_presencas where id::text = :l", l=REPETIDA)
        for x in sobras:
            await q("delete from legendarios_presencas_pessoas where id = :i", i=x.id)
        await q("update legendarios_presencas set is_open = false, updated_at = now() where id::text = :l", l=ANTIGA)
        await q("update legendarios_eventos set recorrencia_duracao_minutos = 45, updated_at = now() where id = :e", e=certa.evento_id)
        for lista in (CERTA, REPETIDA, ANTIGA):
            await q("insert into audit_logs (id, workspace_id, action, resource_type, resource_id, user_email, user_agent, created_at, updated_at) values (gen_random_uuid(), :w, 'legendarios.acerto_2812', 'legendario_presenca', :r, 'nilo@agy0', 'nilo-porta', now(), now())", w=certa.workspace_id, r=lista)
        c, r, a = [(await pessoas(x)).all() for x in (CERTA, REPETIDA, ANTIGA)]
        if {x.person_id for x in c} != na_certa | na_repetida or (len(c), len(r), len(a)) != (14, 0, 17):
            return "RECUSADO: o resultado não bateu. Nada foi alterado."
        print(f"Depois: on-line de 28/12 com {len(c)} pessoas, em uma lista só; presencial de 27/11 com {len(a)}, fechada; on-line com 45 minutos.")
        if simular:
            await s.rollback()
            return "SIMULADO: nada foi alterado."
        await s.commit()
        return "FEITO: listas acertadas."
r = asyncio.run(main())
print(r)
sys.exit(3 if r.startswith("RECUSADO") else 0)
'''


def registrar(texto):
    linha = f"{datetime.datetime.now().astimezone().isoformat(timespec='seconds')} {texto}"
    with open(PASTA / "registro.log", "a", encoding="utf-8") as f:
        f.write(linha + "\n")
    syslog.syslog(texto)


def saida(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL, timeout=60).stdout.strip()


def baixar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "nilo-porta"}), timeout=20) as r:
        return json.load(r)


def estado():
    s = baixar(SAUDE)
    print(f"{s.get('status')} | versão {s.get('version')} | commit {saida('git', '-C', PROD, 'rev-parse', 'HEAD')}")
    return 0


def na_api(programa, *args):
    return subprocess.run(["docker", "exec", "-i", "-w", "/app", API, "python", "-", *args],
                          input=programa, text=True, timeout=90).returncode


def criar_nilo():
    senha = sys.stdin.readline(200).strip()
    if not SENHA.fullmatch(senha):
        print("RECUSADO: a senha precisa ter de 32 a 72 letras, números, - ou _.")
        return 3
    return subprocess.run(["docker", "exec", "-i", "-e", "SENHA_NILO", "-w", "/app", API, "python", "-"],
                          input=USUARIO_DO_NILO, text=True, timeout=90, env={**os.environ, "SENHA_NILO": senha}).returncode


def recusa_da_master(commit):
    """Diz por que o commit não vale como a master aprovada, ou None se ele vale."""
    atual = saida("git", "-C", PROD, "ls-remote", "origin", "refs/heads/master").split()[0]
    if atual != commit:
        return f"RECUSADO: a master está em {atual}, e não no commit aprovado."
    testes = {c["name"]: c["conclusion"] for c in baixar(CHECKS.format(commit))["check_runs"]}
    if testes.get("api") != "success" or testes.get("web") != "success":
        return "RECUSADO: os testes api e web da master não estão verdes."
    return None


def no_github(caminho):
    """Só leitura, com o gh que a publicação já usa neste servidor: os satélites são repositórios privados."""
    return json.loads(saida("bash", "-lc", 'exec gh api "$0"', f"repos/{MANTENEDOR}/{caminho}"))


def recusa_do_satelite(dominio, pasta, commit):
    """A master dos satélites não é protegida: aqui o merge de Maurício é conferido, e não suposto."""
    atual = saida("git", "-C", pasta, "ls-remote", "origin", "refs/heads/master").split()[0]
    if atual != commit:
        return f"RECUSADO: a master está em {atual}, e não no commit aprovado."
    pedidos = [p["number"] for p in no_github(f"{dominio}/commits/{commit}/pulls") if p["merge_commit_sha"] == commit]
    if len(pedidos) != 1 or (no_github(f"{dominio}/pulls/{pedidos[0]}").get("merged_by") or {}).get("login") != MANTENEDOR:
        return "RECUSADO: esse commit não é um merge feito por Maurício."
    # O RDO não tem testes no GitHub. Os dos satélites rodam de novo na publicação, antes de qualquer mudança.
    testes = no_github(f"{dominio}/commits/{commit}/check-runs?per_page=100")["check_runs"]
    if any(t["conclusion"] not in ("success", "skipped", "neutral") for t in testes):
        return "RECUSADO: há teste da master que falhou ou ainda não terminou."
    return None


def atualizar(commit):
    if recusa := recusa_da_master(commit):
        print(recusa)
        return 3
    # O merge de Maurício é a autorização: confere quem juntou, e não só que está na master.
    pedidos = [p["number"] for p in baixar(f"{REPO}/commits/{commit}/pulls") if p["merge_commit_sha"] == commit]
    if len(pedidos) != 1 or (baixar(f"{REPO}/pulls/{pedidos[0]}").get("merged_by") or {}).get("login") != MANTENEDOR:
        print("RECUSADO: esse commit não é um merge feito por Maurício.")
        return 3
    with urllib.request.urlopen(CODIGO.format(commit), timeout=20) as r:
        novo = r.read()
    EM_USO.parent.mkdir(parents=True, exist_ok=True)
    fd, nome = tempfile.mkstemp(dir=EM_USO.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(novo)
        teste = subprocess.run([sys.executable, "-I", nome], capture_output=True, text=True, timeout=90,
                               env={**os.environ, "SSH_ORIGINAL_COMMAND": "estado"})
        if teste.returncode != 0:
            print("RECUSADO: a versão nova não passou no teste. A anterior continua em uso.")
            return 3
        os.replace(nome, EM_USO)
    finally:
        pathlib.Path(nome).unlink(missing_ok=True)
    print("FEITO: programa atualizado.")
    return 0


def publicar(commit, simular):
    if recusa := recusa_da_master(commit):
        print(recusa)
        return 3
    return rodar_publicacao(PROD, commit, simular, [])


def publicar_satelite(nome, commit, simular):
    lista = json.loads(pathlib.Path(PROD, "deploy/satellites.json").read_text(encoding="utf-8"))["satellites"]
    [satelite] = [s for s in lista if s["slug"] == nome]
    if recusa := recusa_do_satelite(satelite["domain"], satelite["prod_path"], commit):
        print(recusa)
        return 3
    return rodar_publicacao(satelite["prod_path"], commit, simular, [satelite])


def copiar_banco():
    """Cópia do banco antes de mudar a produção. Guarda as três últimas."""
    copia = PASTA / f"antes-de-publicar-{int(time.time())}.dump"
    with open(copia, "wb") as f:
        subprocess.run(["docker", "exec", POSTGRES, "sh", "-c", 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"'],
                       stdout=f, stdin=subprocess.DEVNULL, check=True, timeout=600)
    for velha in sorted(PASTA.glob("antes-de-publicar-*.dump"))[:-3]:
        velha.unlink()
    print(f"Cópia do banco: {copia} ({copia.stat().st_size // 1024} KB)", flush=True)


def acertar_listas(simular):
    if not simular:
        copiar_banco()
    return na_api(ACERTO_DAS_LISTAS, "simular" if simular else "aplicar")


def rodar_publicacao(pasta, commit, simular, satelites):
    """Roda o sf-atualiza-prod.sh. Sem satélites, publica só o SoftForge; com um, só ele."""
    trava = open(PASTA / "publicar.lock", "w")
    try:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("RECUSADO: já há uma publicação em andamento.")
        return 3
    if not simular and not satelites:  # satélite é só tela: não muda o banco
        copiar_banco()
    manifesto = PASTA / "satelites-da-vez.json"
    manifesto.write_text(json.dumps({"satellites": satelites}), encoding="utf-8")
    log = PASTA / f"publicar-{int(time.time())}.log"
    # O exec evita o ~/.bash_logout, que trocava o código de saída por 1 mesmo com sucesso.
    cmd = ["bash", "-lc", 'exec bash "$0" "$@"', f"{PROD}/scripts/sf-atualiza-prod.sh"] + (["--dry-run"] if simular else [])
    ambiente = {**os.environ, "SATELLITES_MANIFEST": str(manifesto), "SF_ONLY_SATELLITES": "1" if satelites else "0"}
    # Sessão própria: se a conexão cair, a publicação termina assim mesmo, com a trava presa a ela.
    with open(log, "wb") as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
                             pass_fds=(trava.fileno(),), env=ambiente)
    with open(log, encoding="utf-8", errors="replace") as f:
        while True:
            fim = p.poll() is not None
            print(f.read(), end="", flush=True)
            if fim:
                break
            time.sleep(0.5)
    if p.returncode == 0 and not simular:
        no_ar = saida("git", "-C", pasta, "rev-parse", "HEAD")
        if no_ar != commit:
            print(f"ATENÇÃO: a produção ficou em {no_ar}, e não no commit aprovado.")
            return 4
    return p.returncode


def main():
    os.umask(0o077)
    PASTA.mkdir(parents=True, exist_ok=True)
    pedido = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    try:
        partes = shlex.split(pedido)
    except ValueError:
        partes = []
    if partes[:1] != ["atualizar"] and EM_USO.exists() and pathlib.Path(__file__).resolve().parent != EM_USO.parent.resolve():
        os.execv(sys.executable, [sys.executable, "-I", str(EM_USO)])
    match partes:
        case ["estado"]:
            acao = estado
        case ["publicar", c] if COMMIT.fullmatch(c):
            acao = lambda: publicar(c, False)
        case ["publicar", c, "simular"] if COMMIT.fullmatch(c):
            acao = lambda: publicar(c, True)
        case ["publicar-satelite", n, c] if n in SATELITES and COMMIT.fullmatch(c):
            acao = lambda: publicar_satelite(n, c, False)
        case ["publicar-satelite", n, c, "simular"] if n in SATELITES and COMMIT.fullmatch(c):
            acao = lambda: publicar_satelite(n, c, True)
        case ["desativar" | "reativar" as a, e] if EMAIL.fullmatch(e):
            acao = lambda: na_api(CADASTRO, a, e)
        case ["executar-em", p, h] if PROJETO.fullmatch(p) and SERVIDOR.fullmatch(h):
            acao = lambda: na_api(SERVIDOR_DO_PROJETO, p, h)
        case ["criar-nilo"]:
            acao = criar_nilo
        case ["acesso-nilo"]:
            acao = lambda: na_api(ACESSO_DO_NILO)
        case ["acertar-listas-2812"]:
            acao = lambda: acertar_listas(False)
        case ["acertar-listas-2812", "simular"]:
            acao = lambda: acertar_listas(True)
        case ["atualizar", c] if COMMIT.fullmatch(c):
            acao = lambda: atualizar(c)
        case _:
            registrar(f"NEGADO {pedido[:200]!r}")
            print("NEGADO: esta chave só aceita estado, publicar, publicar-satelite, desativar, reativar, executar-em, criar-nilo, acesso-nilo, acertar-listas-2812 e atualizar.")
            return 2
    registrar(f"PEDIDO {shlex.join(partes)}")
    try:
        codigo = acao()
    except Exception as erro:
        registrar(f"ERRO {shlex.join(partes)}: {type(erro).__name__}")
        print(f"ERRO: {type(erro).__name__}: {str(erro)[:300]}")
        return 1
    registrar(f"FIM {shlex.join(partes)} código={codigo}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
