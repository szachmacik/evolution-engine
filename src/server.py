"""
Evolution Engine HTTP Server
Wystawia API do triggerowania cykli ewolucji i odczytu wiedzy.
"""
from fastapi import FastAPI, BackgroundTasks, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
import asyncio, os, logging
from datetime import datetime, timezone
from supabase import create_client

from evolve import run_evolution_cycle, load_current_knowledge, WORKSPACE_DESCRIPTIONS

log = logging.getLogger("server")
app = FastAPI(title="Holon Evolution Engine", version="2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

supabase = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
ENGINE_SECRET = os.environ.get("ENGINE_SECRET", "")

_running = False

def require_auth(x_engine_secret: str = Header(None)):
    if not ENGINE_SECRET:  # fail closed: no secret configured
        raise HTTPException(503, "ENGINE_SECRET not set")
    if x_engine_secret != ENGINE_SECRET:
        raise HTTPException(401, "Unauthorized")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "evolution-engine",
        "running": _running,
        "ts": datetime.now(timezone.utc).isoformat()
    }


@app.post("/evolve")
async def trigger_evolution(background_tasks: BackgroundTasks,
                             x_engine_secret: str = Header(None)):
    require_auth(x_engine_secret)
    global _running
    if _running:
        return {"status": "already_running", "message": "Kairos — czekaj na właściwy moment"}
    _running = True
    async def run():
        global _running
        try:
            await run_evolution_cycle()
        finally:
            _running = False
    background_tasks.add_task(run)
    return {"status": "started", "message": "Cykl ewolucji rozpoczęty (Kairos)"}


@app.get("/knowledge")
async def get_knowledge(domain: str = None):
    """Zwróć aktualną bazę wiedzy."""
    try:
        q = supabase.table("evolution_knowledge").select("*")
        if domain:
            q = q.eq("domain", domain)
        result = q.order("created_at", desc=True).limit(100).execute()
        return {"data": result.data, "count": len(result.data or [])}
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/files/{filename}")
async def get_file(filename: str):
    """Zwróć SKILL.md, MEMORY.md lub HOLON.md."""
    if filename not in ["SKILL.md", "MEMORY.md", "HOLON.md"]:
        raise HTTPException(404, "File not found")
    try:
        result = supabase.table("evolution_files")\
            .select("content,updated_at")\
            .eq("filename", filename).single().execute()
        if not result.data:
            raise HTTPException(404, "Not yet generated")
        return {"filename": filename, "content": result.data["content"],
                "updated_at": result.data["updated_at"]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/workspaces")
async def list_workspaces():
    """Lista workspace'ów AnythingLLM."""
    try:
        result = supabase.table("evolution_workspaces").select("*").execute()
        return {"workspaces": result.data}
    except Exception as e:
        return {"workspaces": list(WORKSPACE_DESCRIPTIONS.keys())}


@app.get("/stats")
async def stats():
    """Statystyki ewolucji."""
    try:
        processed = supabase.table("evolution_processed").select("id", count="exact", head=True).execute()
        knowledge = supabase.table("evolution_knowledge").select("id", count="exact", head=True).execute()
        workspaces = supabase.table("evolution_workspaces").select("id", count="exact", head=True).execute()
        files_result = supabase.table("evolution_files").select("filename,updated_at").execute()
        return {
            "processed_sources": processed.count,
            "knowledge_entries": knowledge.count,
            "workspaces": workspaces.count,
            "files": [{"name": f["filename"], "updated": f["updated_at"]} for f in (files_result.data or [])],
            "domains": list(WORKSPACE_DESCRIPTIONS.keys()),
        }
    except Exception as e:
        raise HTTPException(500, str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 3000)))
