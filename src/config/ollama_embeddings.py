"""Inspect the running Ollama model and support explicit historical windows."""

import httpx
from langchain_core.embeddings import Embeddings
from ollama import Client


class WindowedOllamaEmbeddings(Embeddings):
    def __init__(self, *, base_url: str, model: str, dimensions: int, num_ctx: int | None = None):
        if num_ctx is not None and num_ctx < 1:
            raise ValueError("A janela do Ollama deve ser positiva.")
        self.client = Client(host=base_url, timeout=180)
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.dimensions = dimensions
        self.num_ctx = num_ctx

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        settings = {}
        if self.num_ctx is not None:
            settings = {"options": {"num_ctx": self.num_ctx}, "truncate": False}
        return self.client.embed(
            model=self.model,
            input=texts,
            dimensions=self.dimensions,
            **settings,
        ).embeddings

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

    def verify_loaded_model(self) -> dict:
        self.embed_query("Verificação da janela de embeddings")
        model = next((item for item in self.client.ps().models if item.name == self.model), None)
        observed = model.context_length if model is not None else None
        if self.num_ctx is not None and observed != self.num_ctx:
            raise ValueError(f"Janela do Ollama: solicitada={self.num_ctx}, observada={observed}.")
        return {
            "num_ctx": self.num_ctx,
            "context_length": observed,
            "truncate": False if self.num_ctx is not None else None,
            "model_digest": model.digest if model is not None else None,
            "quantization": model.details.quantization_level if model and model.details else None,
            "ollama_version": httpx.get(
                f"{self.base_url}/api/version", timeout=10,
            ).raise_for_status().json()["version"],
        }
