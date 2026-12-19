from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv
import httpx
import streamlit as st

from src.settings import ROOT, project_env

load_dotenv(ROOT / ".env")
API = project_env("API_URL", "http://127.0.0.1:8000").rstrip("/")
DEMO = "https://github.com/nsidnev/fastapi-realworld-example-app"
METHODS = {"tfidf": "TF-IDF", "bm25": "BM25", "dense": "Dense (MiniLM + FAISS)", "hybrid": "Hybrid (BM25 + dense)"}
LANGUAGES = {".py": "python", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript"}
STANDARD = "Standard chat"
ADVISORY = "Evidence check"
STRICT = "Require evidence"


def request(method, path, body=None, *, report_error=st.error):
    try:
        response = httpx.request(method, API + path, json=body, timeout=140)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as error:
        response = error.response
        try:
            detail = response.json().get("detail", "Request failed.")
        except (ValueError, AttributeError):
            detail = "Request failed."
        if isinstance(detail, list):
            detail = " · ".join(item["msg"] for item in detail)
        report_error(detail)
    except httpx.RequestError:
        report_error("The Code MindAI backend is unreachable. Check that FastAPI is running.")
    return None


def github_link(repo, citation):
    source = repo["source"].rstrip("/").removesuffix(".git")
    if not source.startswith("https://github.com/") or not repo["commit"]:
        return None
    path = quote(citation["path"], safe="/")
    return f"{source}/blob/{repo['commit']}/{path}#L{citation['start_line']}-L{citation['end_line']}"


def render_answer(answer, repo):
    st.text(answer["text"])
    st.caption(f"{answer['elapsed_ms'] / 1000:.2f} s response time")
    for citation in answer["citations"]:
        label = f"{citation['label']} · {citation['path']} · Lines {citation['start_line']}–{citation['end_line']}"
        permalink = github_link(repo, citation)
        if permalink:
            st.link_button(label, permalink)
        else:
            st.text(label)
    if answer["retrieved"]:
        with st.expander(f"Retrieved source ({len(answer['retrieved'])})"):
            for hit in answer["retrieved"]:
                chunk = hit["chunk"]
                label = f"#{hit['rank']}  {chunk['path']}:{chunk['start_line']}–{chunk['end_line']}"
                if permalink := github_link(repo, chunk):
                    st.link_button(label, permalink)
                else:
                    st.text(label)
                st.code(chunk["text"], language=LANGUAGES.get(Path(chunk["path"]).suffix, "text"))


def render_turn(turn, repo):
    if turn["mode"] != STANDARD:
        assessment = turn["assessment"]
        if assessment:
            with st.container(border=True):
                st.markdown(f"**{turn['mode']}**")
                predictions = assessment["predictions"]
                answerability = "Likely available" if predictions["answerable"]["positive"] else "Unclear"
                coverage = "Likely complete" if predictions["covered"]["positive"] else "May be incomplete"
                columns = st.columns(2)
                columns[0].caption("Answer in repository")
                columns[0].text(answerability)
                columns[1].caption("Coverage of retrieved code")
                columns[1].text(coverage)
                if turn["blocked"]:
                    st.warning("Answer skipped. Open the ranked source or try naming a function, route or file.")
                hits = assessment["dense_hits"]
                if hits and turn["answer"] is None:
                    with st.expander(f"Ranked source ({len(hits)})", expanded=turn["blocked"]):
                        for rank, hit in enumerate(hits, start=1):
                            name = f"{rank}. {hit['path']} · Lines {hit['start_line']}–{hit['end_line']}"
                            link = github_link(repo, hit)
                            if link:
                                st.link_button(name, link)
                            else:
                                st.text(name)
                st.caption("Model estimates. Review the source to verify claims.")
        elif turn["blocked"]:
            st.warning("Evidence check unavailable. Ask again in Standard chat or check the backend's dense index settings.")
        else:
            st.info("Evidence check unavailable. The answer request uses Dense retrieval.")
        if turn["assessment_error"]:
            st.caption(turn["assessment_error"])

    if turn["answer"] is not None:
        render_answer(turn["answer"], repo)
    elif not turn["blocked"]:
        st.error(turn["answer_error"] or "The answer request failed. Try asking again.")


def submit_question(repo_id, question, chat, mode, method, k):
    repo_path = f"/repositories/{repo_id}"
    assessment = None
    assessment_errors, answer_errors = [], []
    if mode != STANDARD:
        assessment = request("POST", repo_path + "/answerability", {"question": question},
                             report_error=assessment_errors.append)
    blocked = mode == STRICT and (
        not assessment or not all(assessment["predictions"][label]["positive"] for label in ("answerable", "covered"))
    )
    turn = {"question": question, "answer": None, "mode": mode, "assessment": assessment, "blocked": blocked,
            "assessment_error": next(iter(assessment_errors), None)}
    if not blocked:
        body = {"question": question, "method": method, "top_k": k, "session_id": chat["session"]}
        if mode != STANDARD:
            body.update(method="dense", top_k=5, session_id=None, standalone=True)
        result = request("POST", repo_path + "/ask", body, report_error=answer_errors.append)
        if result:
            turn["answer"] = result["answer"]
            if mode == STANDARD:
                chat["session"] = result["session_id"]
    turn["answer_error"] = next(iter(answer_errors), None)
    chat["turns"].append(turn)
    return turn


@st.fragment(run_every=1)
def monitor(repo):
    updated = request("GET", f"/repositories/{repo['id']}/status")
    if not updated:
        return
    if updated["state"] in {"ready", "failed"}:
        st.session_state.repositories[repo["id"]] = updated
        st.rerun()
    stages = {"queued": 0, "reading source": 15, "chunking": 35,
              "lexical indexing": 55, "embedding and vector indexing": 75}
    st.progress(stages.get(updated["stage"], 0), text=updated["stage"].capitalize())
    st.caption(f"{updated['files']} source files discovered")


def main():
    st.set_page_config(page_title="Code MindAI", layout="centered")
    st.session_state.setdefault("repositories", {})
    st.session_state.setdefault("conversations", {})
    health = request("GET", "/health")
    st.title("Code MindAI")
    st.caption("Explore a repository through questions and jump directly to the source.")
    with st.sidebar:
        st.header("Repository")
        st.link_button("Open architecture map", API + "/")
        if health and health.get("review_available"):
            st.link_button("Review experiment answers", API + "/review")
        with st.form("repository"):
            source = st.text_input("Public GitHub URL", value=DEMO)
            if st.form_submit_button("Index repository", type="primary"):
                repo = request("POST", "/repositories", {"source": source})
                if repo:
                    st.session_state.repositories[repo["id"]] = repo
                    st.session_state.selected_repo = repo["id"]
        if not st.session_state.repositories:
            return
        repo_labels = {
            key: f"{item['source'].rstrip('/').split('/')[-1]} · {key[:6]}"
            for key, item in st.session_state.repositories.items()
        }
        selected = st.selectbox(
            "Indexed repositories", list(repo_labels), key="selected_repo", format_func=repo_labels.__getitem__,
        )
        repo = st.session_state.repositories[selected]
        if repo["state"] == "ready":
            st.divider()
            mode = STANDARD
            if "dense" in repo["methods"]:
                mode = st.radio(
                    "Answer mode", [STANDARD, ADVISORY, STRICT], index=1, key=f"answer_mode_{selected}",
                    help="Evidence check shows the classifier's estimates. Require evidence answers only when both checks pass.",
                )
            if mode == STANDARD:
                method = st.selectbox("Retrieval method", repo["methods"], format_func=METHODS.get,
                                      index=repo["methods"].index("hybrid") if "hybrid" in repo["methods"] else 0,
                                      key=f"method_{selected}")
                k = st.select_slider("Retrieved chunks (Top-K)", options=[3, 5, 10], value=5, key=f"k_{selected}")
            else:
                method, k = "dense", 5
                st.caption("Dense retrieval uses five snippets per question. Switch to Standard chat for follow-up context.")
            if st.button("New chat"):
                st.session_state.conversations.pop(selected, None)

    if repo["state"] in {"pending", "indexing"}:
        monitor(repo)
        return
    if repo["state"] == "failed":
        st.error(repo["error"])
        return
    st.text(repo["source"])
    columns = st.columns(3)
    columns[0].metric("Source files", repo["files"])
    columns[1].metric("Chunks", repo["chunks"])
    columns[2].metric("Commit", repo["commit"][:9] if repo["commit"] else "Local files")
    if health and health["provider"] == "extractive":
        st.info("Offline demo mode shows a source excerpt for each match. Configure Ollama or an API for generated answers.")
    st.divider()
    chat = st.session_state.conversations.setdefault(selected, {"session": None, "turns": []})
    for turn in chat["turns"]:
        if isinstance(turn, tuple):
            # Sessions opened before the evidence check stored pairs.
            turn = {"question": turn[0], "answer": turn[1], "mode": STANDARD, "blocked": False}
        with st.chat_message("user"):
            st.text(turn["question"])
        with st.chat_message("assistant"):
            render_turn(turn, repo)
    if question := st.chat_input("Ask about the source code", max_chars=2000):
        with st.chat_message("user"):
            st.text(question)
        with st.spinner("Finding source evidence…"):
            turn = submit_question(selected, question, chat, mode, method, k)
        with st.chat_message("assistant"):
            render_turn(turn, repo)


if __name__ == "__main__":
    main()
