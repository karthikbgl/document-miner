"use client";

import React, { useState, useEffect } from "react";

interface DocItem {
  id: string;
  filename: string;
  status: "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED";
}

interface SourceCitation {
  source_id: number;
  filename: string;
  snippet: string;
}

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function Workspace() {
  const [documents, setDocuments] = useState<DocItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [sources, setSources] = useState<SourceCitation[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);

  const fetchDocuments = async () => {
    try {
      const res = await fetch(`${API_URL}/api/documents`);
      if (res.ok) {
        setDocuments(await res.json());
      }
    } catch (err) {
      console.error("Failed to fetch documents:", err);
    }
  };

  // Poll document status every 3 seconds if any document is still processing
  useEffect(() => {
    fetchDocuments();
  }, []);

  useEffect(() => {
    const hasPending = documents.some(
      (d) => d.status === "PENDING" || d.status === "PROCESSING"
    );
    if (!hasPending) return;

    const interval = setInterval(fetchDocuments, 3000);
    return () => clearInterval(interval);
  }, [documents]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files?.[0]) return;
    setUploading(true);
    const formData = new FormData();
    formData.append("file", e.target.files[0]);

    await fetch(`${API_URL}/api/documents`, {
      method: "POST",
      body: formData,
    });
    setUploading(false);
    fetchDocuments();
  };

  const handleAskQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim() || isStreaming) return;

    setIsStreaming(true);
    setAnswer("");
    setSources([]);

    const response = await fetch(`${API_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });

    if (!response.body) {
      setIsStreaming(false);
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      const chunkText = decoder.decode(value, { stream: true });
      const lines = chunkText.split("\n\n");

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const payload = line.replace("data: ", "").trim();
        if (payload === "[DONE]") break;

        try {
          const parsed = JSON.parse(payload);
          if (parsed.type === "sources") {
            setSources(parsed.data);
          } else if (parsed.type === "token") {
            setAnswer((prev) => prev + parsed.data);
          }
        } catch {
          // Ignore incomplete JSON fragments across chunk boundaries
        }
      }
    }
    setIsStreaming(false);
  };

  return (
    <div className="flex h-screen bg-slate-950 text-slate-100 font-sans">
      {/* Left Sidebar: Knowledge Base */}
      <aside className="w-80 border-r border-slate-800 p-6 flex flex-col">
        <h1 className="text-xl font-bold tracking-tight mb-6">DocuMind RAG</h1>

        <label className="cursor-pointer bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium py-2.5 px-4 rounded-lg text-center transition">
          {uploading ? "Uploading..." : "+ Upload PDF"}
          <input
            type="file"
            accept=".pdf"
            onChange={handleFileUpload}
            className="hidden"
            disabled={uploading}
          />
        </label>

        <div className="mt-8 flex-1 overflow-y-auto space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Indexed Documents
          </h2>
          {documents.map((doc) => (
            <div
              key={doc.id}
              className="p-3 bg-slate-900 border border-slate-800 rounded-lg text-sm"
            >
              <p className="font-medium truncate">{doc.filename}</p>
              <span
                className={`inline-block mt-1 text-xs px-2 py-0.5 rounded ${
                  doc.status === "COMPLETED"
                    ? "bg-emerald-950 text-emerald-400"
                    : doc.status === "FAILED"
                    ? "bg-red-950 text-red-400"
                    : "bg-amber-950 text-amber-400"
                }`}
              >
                {doc.status}
              </span>
            </div>
          ))}
        </div>
      </aside>

      {/* Main Content: Query & Streaming Answer */}
      <main className="flex-1 flex flex-col p-8 max-w-4xl mx-auto w-full">
        <div className="flex-1 overflow-y-auto space-y-6">
          {answer && (
            <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 leading-relaxed whitespace-pre-wrap">
              {answer}
            </div>
          )}

          {sources.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
                Retrieved Context Citations
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {sources.map((src) => (
                  <div
                    key={src.source_id}
                    className="p-3 bg-slate-900/60 border border-slate-800 rounded-lg text-xs"
                  >
                    <span className="font-bold text-indigo-400">
                      [Source {src.source_id}] {src.filename}
                    </span>
                    <p className="text-slate-400 mt-1 line-clamp-3">{src.snippet}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <form onSubmit={handleAskQuestion} className="mt-6 flex gap-3">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question across your uploaded PDFs..."
            className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-4 py-3 text-sm focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={isStreaming}
            className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-6 py-3 rounded-lg text-sm font-medium transition"
          >
            {isStreaming ? "Thinking..." : "Ask"}
          </button>
        </form>
      </main>
    </div>
  );
}
