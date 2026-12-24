"""Retrieval-augmented generation, shared by the worker and the API.

Indexing:  doc_parsing -> chunking -> embedding
Answering: memory -> embedding -> search -> prompt -> llm   (see answer.py)

It imports nothing from api/ or worker/.
"""
