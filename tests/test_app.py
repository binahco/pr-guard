"""pr-guard sin red: GitHub y el modelo son falsos (D4)."""

from __future__ import annotations

import json

import httpx
from gh_app import GitHubClient, PullRequestRef
from llm_client.provider import ProviderResponse

from pr_guard.main import review
from pr_guard.narrate import build_client
from pr_guard.report import MARKER
from pr_guard.rules import check_dataset, check_prompt

REF = PullRequestRef(owner="o", repo="r", number=1)
PROMPT = "prompts/x.md"
DATASET = "evals/x.jsonl"
CASSETTE = "cassettes/c.jsonl"


def prompt(body: str = "Resume.", version: str = "0.1.0", eval_ref: str = DATASET) -> str:
    return f"---\nid: x\nversion: {version}\nschema: s\neval: {eval_ref}\n---\n\n{body}\n"


def cases(n: int = 2, version: str = "0.1.0", kind: str = "schema_match", note: str = "a") -> str:
    case = {"prompt_version": version, "criteria": {"type": kind, "note": note}, "expected": None}
    return "".join(json.dumps(case) + "\n" for _ in range(n))


def messages(issues) -> str:
    return " · ".join(i.message for i in issues)


def test_texto_cambiado_sin_subir_version() -> None:
    found = check_prompt(PROMPT, prompt("A"), prompt("B"), cases(), cassettes_touched=True)
    assert messages(found) == "el texto cambió y la versión sigue en 0.1.0"


def test_un_cambio_completo_no_tiene_hallazgos() -> None:
    after = prompt("B", "0.2.0")
    assert check_prompt(PROMPT, prompt("A"), after, cases(version="0.2.0"), cassettes_touched=True) == []


def test_casos_viejos_y_respuestas_sin_regrabar() -> None:
    found = messages(check_prompt(PROMPT, prompt("A"), prompt("B", "0.2.0"), cases(), cassettes_touched=False))
    assert "son de la versión 0.1.0" in found and "no se regrabaron" in found


def test_un_prompt_nuevo_necesita_casos() -> None:
    assert "no hay casos" in messages(check_prompt(PROMPT, None, prompt(), None, cassettes_touched=True))


def test_espacios_al_final_no_son_un_cambio() -> None:
    assert check_prompt(PROMPT, prompt("A  "), prompt("A"), cases(), cassettes_touched=False) == []


def test_quitar_casos_o_exigencias_se_avisa() -> None:
    assert "pasó de 2 a 1 casos" in messages(check_dataset(DATASET, cases(2), cases(1)))
    assert "2 exigencia(s)" in messages(check_dataset(DATASET, cases(2), cases(2, kind="json_match")))
    assert "se borró" in messages(check_dataset(DATASET, cases(2), None))


def test_cambiar_la_nota_o_anadir_casos_no_se_avisa() -> None:
    assert check_dataset(DATASET, cases(2, note="a"), cases(3, note="b")) == []


class Model:
    name = "stub"

    def __init__(self, text: str = '{"summary": "Añade una regla."}') -> None:
        self.text, self.requests = text, []

    def complete(self, request):
        self.requests.append(request)
        return ProviderResponse(text=self.text, model=request.model)

    def stream(self, request):
        return [self.text]


class GitHub:
    """Un PR como dos árboles de archivos: antes y después."""

    def __init__(self, before: dict[str, str], after: dict[str, str], comments=()) -> None:
        self.before, self.after, self.comments = before, after, list(comments)
        self.written: list[tuple[str, str]] = []

    def _files(self) -> list[dict]:
        out = []
        for path in sorted({*self.before, *self.after}):
            if self.before.get(path) != self.after.get(path):
                status = "added" if path not in self.before else "removed" if path not in self.after else "modified"
                out.append({"filename": path, "status": status})
        return out

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method != "GET":
            self.written.append((request.method, json.loads(request.content)["body"]))
            return httpx.Response(201, json={"html_url": "https://github.com/c"})
        if path == "/user":
            return httpx.Response(200, json={"login": "yo"})
        if path.endswith("/comments"):
            return httpx.Response(200, json=self.comments)
        if path.endswith("/files"):
            return httpx.Response(200, json=self._files())
        if "/compare/" in path:
            return httpx.Response(200, json={"merge_base_commit": {"sha": "viejo"}})
        if "/contents/" in path:
            tree = self.before if request.url.params["ref"] == "viejo" else self.after
            name = path.split("/contents/", 1)[1]
            return httpx.Response(200, text=tree[name]) if name in tree else httpx.Response(404)
        return httpx.Response(200, json={"changed_files": 2, "head": {"sha": "nuevo"}, "base": {"sha": "b"}})


def run_review(github: GitHub, tmp_path, *, post: bool, model: Model | None = None):
    client = GitHubClient("t", transport=httpx.MockTransport(github))
    llm = build_client(model or Model(), span_file=tmp_path / "s.jsonl")
    return review(REF, client, llm, post=post)


def bad_change() -> GitHub:
    return GitHub({PROMPT: prompt("A"), DATASET: cases()}, {PROMPT: prompt("B"), DATASET: cases()})


def good_change(**extra) -> GitHub:
    return GitHub(
        {PROMPT: prompt("A"), DATASET: cases(), CASSETTE: "1"},
        {PROMPT: prompt("B", "0.2.0"), DATASET: cases(version="0.2.0"), CASSETTE: "2"},
        **extra,
    )


def test_ensayo_lista_hallazgos_y_resumen_sin_publicar(tmp_path) -> None:
    github = bad_change()
    code, text = run_review(github, tmp_path, post=False)
    assert code == 1 and "la versión sigue en 0.1.0" in text and "Añade una regla." in text
    assert github.written == []


def test_con_post_publica_un_comentario(tmp_path) -> None:
    github = bad_change()
    assert run_review(github, tmp_path, post=True)[0] == 1
    assert [(m, b.startswith(MARKER)) for m, b in github.written] == [("POST", True)]


def test_un_secreto_en_el_prompt_no_llega_al_modelo(tmp_path) -> None:
    token = "ghp_" + "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    model = Model()
    github = GitHub({PROMPT: prompt("A")}, {PROMPT: prompt(f"Usa {token}")})
    run_review(github, tmp_path, post=False, model=model)
    assert model.requests and token[:12] not in json.dumps(model.requests[0].messages)


def test_si_el_modelo_falla_el_aviso_sale_igual(tmp_path) -> None:
    code, text = run_review(bad_change(), tmp_path, post=False, model=Model("no es json"))
    assert code == 1 and "según el modelo" not in text


def test_la_salida_del_modelo_no_menciona_ni_enlaza(tmp_path) -> None:
    model = Model('{"summary": "Avisa a @alguien en https://mal.example <img>"}')
    _, text = run_review(bad_change(), tmp_path, post=False, model=model)
    note = next(line for line in text.splitlines() if line.startswith("> "))
    assert "@" not in note and "https" not in note and "<" not in note


def test_un_pr_correcto_no_se_comenta_ni_llama_al_modelo(tmp_path) -> None:
    github, model = good_change(), Model()
    code, _ = run_review(github, tmp_path, post=True, model=model)
    assert code == 0 and github.written == [] and model.requests == []


def test_un_aviso_anterior_se_corrige(tmp_path) -> None:
    github = good_change(comments=[{"id": 5, "user": {"login": "yo"}, "body": MARKER}])
    run_review(github, tmp_path, post=True)
    assert [m for m, _ in github.written] == ["PATCH"]


def test_una_ruta_de_dataset_hostil_no_se_pide(tmp_path) -> None:
    after = prompt("B", "0.2.0", eval_ref="../../../../user")
    code, text = run_review(GitHub({PROMPT: prompt("A")}, {PROMPT: after}), tmp_path, post=False)
    assert code == 1 and "no hay casos" in text
