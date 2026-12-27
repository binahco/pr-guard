"""pr-guard sin red: GitHub y el modelo son falsos (D4).

Los secretos falsos se arman por partes para que este archivo no contenga ninguno.
"""

from __future__ import annotations

import json

import httpx
from gh_app import AddedBlock, GitHubClient, PullChanges, PullRequestRef
from llm_client.provider import ProviderResponse

from pr_guard.main import review
from pr_guard.narrate import build_client
from pr_guard.report import MARKER, render
from pr_guard.scan import Hit, scan

TOKEN = "ghp_" + "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
REF = PullRequestRef(owner="o", repo="r", number=1)


def block(text: str, path: str = "app.py", start: int = 10) -> AddedBlock:
    return AddedBlock(path=path, start_line=start, text=text)


def diff(*lines: str) -> str:
    added = "\n".join(f"+{line}" for line in lines)
    return f"diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -0,0 +1,{len(lines)} @@\n{added}\n"


class Model:
    name = "stub"

    def __init__(self, text: str = '{"summary": "Revoca el token."}') -> None:
        self.text, self.requests = text, []

    def complete(self, request):
        self.requests.append(request)
        return ProviderResponse(text=self.text, model=request.model)

    def stream(self, request):
        return [self.text]


class GitHub:
    def __init__(self, final: str, history: str | None = None, comments=()) -> None:
        self.final, self.history, self.comments = final, history or final, list(comments)
        self.written: list[tuple[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method != "GET":
            self.written.append((request.method, json.loads(request.content)["body"]))
            return httpx.Response(201, json={"html_url": "https://github.com/c"})
        if path == "/user":
            return httpx.Response(200, json={"login": "yo"})
        if path.endswith("/comments"):
            return httpx.Response(200, json=self.comments)
        if path.endswith("/pulls/1/commits"):
            return httpx.Response(200, json=[{"sha": "abc1234def", "parents": [1]}])
        if request.headers["accept"].endswith(".diff"):
            return httpx.Response(200, text=self.history if "/commits/" in path else self.final)
        return httpx.Response(200, json={"commits": 1, "changed_files": 1})


def run_review(github: GitHub, tmp_path, *, post: bool, model: Model | None = None):
    client = GitHubClient("t", transport=httpx.MockTransport(github))
    llm = build_client(model or Model(), span_file=tmp_path / "s.jsonl")
    return review(REF, client, llm, post=post)


def test_encuentra_con_archivo_y_linea_una_sola_vez() -> None:
    changes = PullChanges(final=[block(f'x = 1\ntoken = "{TOKEN}"')], history={})
    assert [(h.type, h.line) for h in scan(changes)] == [("github_token", 11)]


def test_los_datos_personales_no_son_secretos() -> None:
    changes = PullChanges(final=[block("ana@example.com +57 300 123 4567 10.0.0.1")], history={})
    assert scan(changes) == []


def test_lo_borrado_despues_se_senala_como_historial() -> None:
    changes = PullChanges(final=[block(AWS)], history={"abc1234def": [block(f"{AWS}\n{TOKEN}")]})
    assert [(h.type, h.commit) for h in scan(changes)] == [("aws_access_key", None), ("github_token", "abc1234")]


def test_ni_el_comentario_ni_el_modelo_reciben_el_valor_ni_la_ruta(tmp_path) -> None:
    model = Model()
    github = GitHub(diff(f"A = '{TOKEN}'"))
    code, text = run_review(github, tmp_path, post=False, model=model)
    sent = json.dumps(model.requests[0].messages)
    assert code == 1 and "Revoca el token." in text
    assert TOKEN not in text and TOKEN[:12] not in text
    assert TOKEN[:12] not in sent and "app.py" not in sent
    assert github.written == []


def test_con_post_publica_un_comentario(tmp_path) -> None:
    github = GitHub(diff(AWS))
    code, _ = run_review(github, tmp_path, post=True)
    assert code == 1
    assert [(m, b.startswith(MARKER)) for m, b in github.written] == [("POST", True)]


def test_si_el_modelo_falla_el_aviso_sale_igual(tmp_path) -> None:
    code, text = run_review(GitHub(diff(AWS)), tmp_path, post=False, model=Model("no es json"))
    assert code == 1 and "clave de AWS" in text and "Sugerencia" not in text


def test_la_salida_del_modelo_no_menciona_ni_enlaza(tmp_path) -> None:
    model = Model('{"summary": "Avisa a @alguien en https://mal.example <img>"}')
    _, text = run_review(GitHub(diff(AWS)), tmp_path, post=False, model=model)
    note = next(line for line in text.splitlines() if line.startswith("> "))
    assert "@" not in note and "https" not in note and "<" not in note


def test_un_pr_limpio_no_se_comenta(tmp_path) -> None:
    github = GitHub(diff("x = 1"))
    code, _ = run_review(github, tmp_path, post=True)
    assert code == 0 and github.written == []


def test_un_aviso_anterior_se_corrige(tmp_path) -> None:
    github = GitHub(diff("x = 1"), comments=[{"id": 5, "user": {"login": "yo"}, "body": MARKER}])
    run_review(github, tmp_path, post=True)
    assert [m for m, _ in github.written] == ["PATCH"]


def test_una_ruta_hostil_no_rompe_la_tabla() -> None:
    body = render([Hit(type="jwt", path=f"a|`b`/{TOKEN}", line=1)], commits=1, unreadable=[])
    assert TOKEN not in body and "a/'b'/" in body
