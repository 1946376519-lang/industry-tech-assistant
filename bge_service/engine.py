"""Local CUDA adapter for BAAI/bge-reranker-v2-m3 (Apache-2.0).

Sources: the official model card's Transformers query/passage scoring example
https://huggingface.co/BAAI/bge-reranker-v2-m3 and the official FlagEmbedding
project https://github.com/FlagOpen/FlagEmbedding informed paired scoring and
FP16 inference. This project's service, validation, truncation evidence and
concurrency adapter are original integration code; no training is performed.
Only the seven verified assets of the fixed upstream revision are loaded.
Torch and Transformers are imported at startup only, in the isolated runtime.
"""

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path


MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
DEVICE = "cuda:0"
DTYPE = "float16"
MAX_LENGTH = 512
QUERY_MAX_TOKENS = 192
BATCH_SIZE = 3

# Fixed upstream bytes, not a runtime dependency on the one-off probe manifest.
ASSETS = {
    "config.json": (795, "13dcd6c31d9fec9d1d8e158702072f62d7fa7d312a64b9fe057bec9a08cfe41a"),
    "tokenizer_config.json": (1173, "7e4c1cc848840aeccdd763458c18dd525eb0f795c992e00ebe9c28554e7db2d4"),
    "special_tokens_map.json": (964, "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835"),
    "tokenizer.json": (17098273, "69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15"),
    "sentencepiece.bpe.model": (5069051, "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865"),
    "README.md": (17229, "c887aa6dd2598f908bf0582ca7068cc816585c7a1b6a07df305b631ede0cb174"),
    "model.safetensors": (2271071852, "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286"),
}


class QueryTooLongError(ValueError):
    pass


class ModelUnavailableError(RuntimeError):
    pass


class ModelOutOfMemoryError(RuntimeError):
    pass


def verify_model_assets(model_path):
    """Hash local files before loading; never resolve an HF repository remotely."""
    try:
        directory = Path(model_path).resolve(strict=True)
        if not directory.is_dir():
            raise ModelUnavailableError("Local model assets are unavailable")
        for name, (size, digest) in ASSETS.items():
            asset = directory / name
            if not asset.is_file() or asset.stat().st_size != size:
                raise ModelUnavailableError("Local model assets are unavailable")
            checksum = hashlib.sha256()
            with asset.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    checksum.update(chunk)
            if checksum.hexdigest() != digest:
                raise ModelUnavailableError("Local model assets are unavailable")
        return directory
    except (OSError, TypeError, ValueError) as exc:
        raise ModelUnavailableError("Local model assets are unavailable") from exc


@dataclass(frozen=True)
class PreparedPair:
    features: dict
    evidence: dict


def prepare_pairs(tokenizer, ranking_query, papers):
    """Keep the whole query and derive evidence from actual, unpadded pair IDs."""
    query_ids = tokenizer(ranking_query, add_special_tokens=False)["input_ids"]
    if len(query_ids) > QUERY_MAX_TOKENS:
        raise QueryTooLongError("Matching query exceeds the token limit")
    prepared = []
    for paper in papers:
        passage = paper["title"] + "\n" + paper["abstract"]
        complete = tokenizer(ranking_query, passage, add_special_tokens=True, truncation=False,
                             padding=False, return_attention_mask=True)
        encoded = tokenizer(ranking_query, passage, add_special_tokens=True, truncation="only_second",
                            max_length=MAX_LENGTH, padding=False, return_attention_mask=True)
        input_ids = list(encoded["input_ids"])
        sequence_ids = encoded.sequence_ids()
        passage_ids = [token for token, sequence in zip(input_ids, sequence_ids) if sequence == 1]
        retained_query = [token for token, sequence in zip(input_ids, sequence_ids) if sequence == 0]
        if retained_query != query_ids or not passage_ids or len(input_ids) > MAX_LENGTH:
            raise RuntimeError("Invalid pair tokenization")
        before, after = len(complete["input_ids"]), len(input_ids)
        evidence = {
            "id": paper["id"], "tokens_before": before, "tokens_after": after,
            "truncated": before > after,
            "passage_used": tokenizer.decode(passage_ids, skip_special_tokens=True,
                                              clean_up_tokenization_spaces=False),
            "input_ids": input_ids,
        }
        prepared.append(PreparedPair(dict(encoded), evidence))
    return prepared


class LocalBGEEngine:
    def __init__(self, tokenizer, model, torch_module):
        self.tokenizer = tokenizer
        self.model = model
        self.torch = torch_module

    @classmethod
    def load(cls, model_path):
        directory = verify_model_assets(model_path)
        import torch
        import transformers
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        if torch.__version__ != "2.10.0+cu128" or transformers.__version__ != "4.57.6":
            raise ModelUnavailableError("The verified isolated runtime is required")
        if not torch.cuda.is_available():
            raise ModelUnavailableError("CUDA is unavailable")
        local_options = {"local_files_only": True, "trust_remote_code": False, "revision": REVISION}
        tokenizer = AutoTokenizer.from_pretrained(str(directory), use_fast=True, **local_options)
        model = AutoModelForSequenceClassification.from_pretrained(
            str(directory), torch_dtype=torch.float16, use_safetensors=True, **local_options,
        )
        model.to(DEVICE)
        model.eval()
        return cls(tokenizer, model, torch)

    def rerank(self, ranking_query, papers):
        try:
            try:
                prepared = prepare_pairs(self.tokenizer, ranking_query, papers)
                scores = []
                with self.torch.inference_mode():
                    for start in range(0, len(prepared), BATCH_SIZE):
                        batch = prepared[start:start + BATCH_SIZE]
                        inputs = self.tokenizer.pad([item.features for item in batch], padding=True, return_tensors="pt")
                        inputs = {key: value.to(DEVICE) for key, value in inputs.items()}
                        logits = self.model(**inputs, return_dict=True).logits.reshape(-1).float().cpu().tolist()
                        if len(logits) != len(batch) or any(not math.isfinite(value) for value in logits):
                            raise RuntimeError("Invalid model scores")
                        scores.extend({**item.evidence, "raw_score": value} for item, value in zip(batch, logits))
                return scores
            finally:
                # Include completed CUDA work in duration and retain the busy
                # slot after failures until launched kernels have finished.
                self.torch.cuda.synchronize(DEVICE)
        except self.torch.cuda.OutOfMemoryError as exc:
            raise ModelOutOfMemoryError("CUDA memory is insufficient") from exc
