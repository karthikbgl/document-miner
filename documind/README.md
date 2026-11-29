# DocuMind: AI-Powered Document Intelligence & RAG Workspace

DocuMind is a full-stack Retrieval-Augmented Generation (RAG) platform that allows users to upload PDF documents, process them asynchronously into vector embeddings, and query their knowledge base with streaming, cited responses.

## Architecture Overview

```text
[Next.js Frontend] 
       │
       ├──► (1) POST /api/documents (Upload PDF) ──► [FastAPI Backend] ──► [PostgreSQL (Metadata)]
       │                                                   │
       │                                                   ▼ (Push Job ID)
       │                                            [Redis Task Queue]
       │                                                   │
       │                                                   ▼ (Pop Job ID)
       │                                          [Background Worker] ──► [OpenAI Embeddings API]
       │                                                   │
       │                                                   ▼ (Store Vectors)
       │                                         [PostgreSQL + pgvector]
       │
       └──► (2) POST /api/chat (SSE Stream) ──────► [FastAPI Backend] ──► [Cosine Similarity Search]
                                                           │                       │
                                                           ▼                       ▼
                                                  [OpenAI Chat API] ◄──── [Top-K Text Chunks]
```

## Quick Start

1. **Configure Environment:**
   ```bash
   cp .env.example .env
   # Edit .env and add your OPENAI_API_KEY
   ```

2. **Launch Services with Docker Compose:**
   ```bash
   docker-compose up --build -d
   ```

3. **Access the Application:**
   - **Frontend UI:** http://localhost:3000
   - **Swagger API Docs:** http://localhost:8000/docs
   - **Worker Logs:** `docker-compose logs -f worker`

## REST API Reference

| Method | Endpoint | Request Body / Params | Response | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/documents` | `multipart/form-data` (`file`: PDF) | `202 Accepted` `{id, filename, status}` | Saves PDF to disk, records metadata, and pushes job ID to Redis. |
| `GET` | `/api/documents` | None | `200 OK` `Array<{id, filename, status, created_at}>` | Lists all documents and their current ingestion pipeline status. |
| `POST` | `/api/chat` | `application/json` `{question, top_k}` | `200 OK` (`text/event-stream`) | Embeds question, retrieves top-K chunks via cosine similarity, and streams cited tokens. |
