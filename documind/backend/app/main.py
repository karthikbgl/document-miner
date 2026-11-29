import os
import shutil
import uuid
import json
import redis
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from openai import OpenAI
from .database import get_db, init_db
from .models import Document, DocumentChunk

app = FastAPI(title="DocuMind RAG API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "/app/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

redis_client = redis.from_url(os.getenv("REDIS_URL"))
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

@app.on_event("startup")
def on_startup():
    init_db()

class ChatRequest(BaseModel):
    question: str
    top_k: int = 4

@app.post("/api/documents", status_code=202)
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    doc_id = uuid.uuid4()
    file_path = os.path.join(UPLOAD_DIR, f"{doc_id}_{file.filename}")

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    new_doc = Document(id=doc_id, filename=file.filename, file_path=file_path, status="PENDING")
    db.add(new_doc)
    db.commit()

    # Enqueue background job
    redis_client.rpush("ingestion_queue", str(doc_id))

    return {"id": str(doc_id), "filename": file.filename, "status": "PENDING"}

@app.get("/api/documents")
def list_documents(db: Session = Depends(get_db)):
    docs = db.query(Document).order_by(Document.created_at.desc()).all()
    return [
        {"id": str(d.id), "filename": d.filename, "status": d.status, "created_at": d.created_at}
        for d in docs
    ]

@app.post("/api/chat")
async def chat_with_documents(request: ChatRequest, db: Session = Depends(get_db)):
    # 1. Embed the user's question
    q_embed_resp = openai_client.embeddings.create(
        input=request.question,
        model="text-embedding-3-small"
    )
    query_vector = q_embed_resp.data[0].embedding

    # 2. Vector similarity search via pgvector cosine_distance (<=>)
    results = (
        db.query(DocumentChunk, Document.filename)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(Document.status == "COMPLETED")
        .order_by(DocumentChunk.embedding.cosine_distance(query_vector))
        .limit(request.top_k)
        .all()
    )

    if not results:
        raise HTTPException(status_code=404, detail="No indexed documents available to answer the query.")

    # 3. Assemble context block & source metadata
    context_blocks = []
    sources = []
    for idx, (chunk, filename) in enumerate(results):
        source_tag = f"[Source {idx+1}: {filename}]"
        context_blocks.append(f"{source_tag}\n{chunk.content}")
        sources.append({"source_id": idx + 1, "filename": filename, "snippet": chunk.content[:150] + "..."})

    system_prompt = (
        "You are a precise document intelligence assistant. Answer the user's question using ONLY "
        "the provided context. Cite your sources inline using [Source X] notation. If the answer "
        "cannot be found in the context, state that clearly.\n\n"
        f"CONTEXT:\n{'---'.join(context_blocks)}"
    )

    # 4. Stream response using Server-Sent Events (SSE)
    def event_stream():
        # First yield the retrieved sources so the UI can display citations immediately
        yield f"data: {json.dumps({'type': 'sources', 'data': sources})}\n\n"

        stream = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": request.question}
            ],
            stream=True,
            temperature=0.1
        )

        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield f"data: {json.dumps({'type': 'token', 'data': delta})}\n\n"

        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
