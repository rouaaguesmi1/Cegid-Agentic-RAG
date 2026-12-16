"""
RAG Integration Example
=======================
Shows how to plug model into an existing RAG pipeline.
"""

from cegid_rag_model import CegidRAGModel


model = CegidRAGModel()


def retrieve_documents(query: str):
    return [
        "Password resets are done via Settings > Security",
        "Passwords expire every 90 days",
        "Contact IT support for reset issues",
    ]


def answer_question(question: str):
    docs = retrieve_documents(question)
    return model.rag_pipeline(question, docs)


if __name__ == "__main__":
    q = "How do I reset my password?"
    print(answer_question(q))