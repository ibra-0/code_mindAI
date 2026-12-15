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


def request(method, path, body=None):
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
        st.error(detail)
    except httpx.RequestError:
        st.error("The Code MindAI backend is unreachable. Check that FastAPI is running.")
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
                st.text(f"#{hit['rank']}  {chunk['path']}:{chunk['start_line']}–{chunk['end_line']}")
                st.code(chunk["text"], language=LANGUAGES.get(Path(chunk["path"]).suffix, "text"))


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
            method = st.selectbox("Retrieval method", repo["methods"], format_func=METHODS.get,
                                  index=repo["methods"].index("hybrid") if "hybrid" in repo["methods"] else 0,
                                  key=f"method_{selected}")
            k = st.select_slider("Retrieved chunks (Top-K)", options=[3, 5, 10], value=5, key=f"k_{selected}")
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
    for question, answer in chat["turns"]:
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"):
            render_answer(answer, repo)
    if question := st.chat_input("Ask about the source code", max_chars=2000):
        with st.chat_message("user"):
            st.text(question)
        with st.spinner("Finding source evidence…"):
            result = request("POST", f"/repositories/{selected}/ask", {
                "question": question, "method": method, "top_k": k, "session_id": chat["session"],
            })
        if result:
            chat["session"] = result["session_id"]
            chat["turns"].append((question, result["answer"]))
            with st.chat_message("assistant"):
                render_answer(result["answer"], repo)


if __name__ == "__main__":
    main()
