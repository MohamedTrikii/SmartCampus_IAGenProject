import json
from urllib.request import Request, urlopen

EMBEDDING_DIMENSION = 768


def embed_texts(
    texts: list[str],
    *,
    base_url: str = "http://ollama:11434",
    model: str = "embeddinggemma",
) -> list[list[float]]:
    """Génère un vecteur par texte, dans le même ordre."""
    if not texts:
        return []

    request = Request(
        f"{base_url.rstrip('/')}/api/embed",
        data=json.dumps({
            "model": model,
            "input": texts,
            "truncate": False,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=120) as response:
        vectors = json.load(response)["embeddings"]

    if len(vectors) != len(texts):
        raise ValueError("Ollama doit renvoyer un vecteur par texte.")
    if any(len(vector) != EMBEDDING_DIMENSION for vector in vectors):
        raise ValueError("Chaque vecteur doit contenir 768 valeurs.")

    return vectors