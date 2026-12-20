"""Length statistics for the units that FastEmbed BM25 actually scores."""

from collections.abc import Iterable
from importlib.metadata import version


def bm25_length_statistics(texts: Iterable[str], language: str) -> dict:
    from fastembed import SparseTextEmbedding
    from fastembed.common.utils import remove_non_alphanumeric

    bm25 = SparseTextEmbedding(model_name="Qdrant/bm25", language=language).model
    lengths = [
        len(bm25._stem(bm25.tokenizer.tokenize(remove_non_alphanumeric(text))))
        for text in texts
    ]
    if not lengths or not any(lengths):
        raise ValueError("O corpus não contém termos para calcular o comprimento médio do BM25.")
    return {
        "language": language,
        "document_count": len(lengths),
        "empty_count": lengths.count(0),
        "term_count": sum(lengths),
        "mean_terms": sum(lengths) / len(lengths),
        "fastembed_version": version("fastembed"),
        "snowball_version": version("py-rust-stemmers"),
    }
