import os
import redis
from pypdf import PdfReader
from openai import OpenAI
from .database import SessionLocal, init_db
from .models import Document, DocumentChunk

REDIS_URL = os.getenv("REDIS_URL")
redis_client = redis.from_url(REDIS_URL)
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 200) -> list[str]:
    chunks = []
    start = 0
    text_length = len(text)
    while start < text_length:
        end = start + chunk_size
        chunks.append(text[start:end].strip())
        start += chunk_size - overlap
    return [c for c in chunks if c]

def process_document(doc_id: str):
    db = SessionLocal()
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        db.close()
        return

    try:
        doc.status = "PROCESSING"
        db.commit()

        # 1. Extract text from PDF
        reader = PdfReader(doc.file_path)
        full_text = "\n".join([page.extract_text() or "" for page in reader.pages])

        # 2. Split into overlapping chunks
        chunks = chunk_text(full_text)
        if not chunks:
            raise ValueError("No readable text extracted from document.")

        # 3. Generate embeddings in a single batch API call
        response = openai_client.embeddings.create(
            input=chunks,
            model="text-embedding-3-small"
        )

        # 4. Store chunks and vectors
        for idx, embedding_data in enumerate(response.data):
            db_chunk = DocumentChunk(
                document_id=doc.id,
                chunk_index=idx,
                content=chunks[idx],
                embedding=embedding_data.embedding
            )
            db.add(db_chunk)

        doc.status = "COMPLETED"
        db.commit()
        print(f"Successfully processed document {doc_id} ({len(chunks)} chunks).")

    except Exception as e:
        db.rollback()
        doc.status = "FAILED"
        db.commit()
        print(f"Failed processing document {doc_id}: {e}")
    finally:
        db.close()

def run_worker():
    init_db()
    print("Worker started. Waiting for ingestion jobs...")
    while True:
        # Blocks until a job is pushed to 'ingestion_queue'
        _, doc_id_bytes = redis_client.blpop("ingestion_queue")
        doc_id = doc_id_bytes.decode("utf-8")
        process_document(doc_id)

if __name__ == "__main__":
    run_worker()
