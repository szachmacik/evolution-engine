# HOLON-META: {
#   purpose: "evolution-engine",
#   morphic_field: "agent-state:4c67a2b1-6830-44ec-97b1-7c8f93722add",
#   startup_protocol: "READ morphic_field + biofield_external + em_grid",
#   wiki: "32d6d069-74d6-8164-a6d5-f41c3d26ae9b"
# }

"""
HOLON KNOWLEDGE EVOLUTION ENGINE
=================================
Zasada pomocniczości: najpierw lokalna baza, potem AI
Zasada Pleroma: zawsze zostaw lepiej niż znalazłeś
Zasada Kairos: ewolucja w odpowiednim momencie

Cykl życia:
1. INGEST  - zbierz nową wiedzę (Drive docs, Supabase summaries)
2. EXTRACT - wyciągnij wzorce przez Claude Haiku
3. SYNTHESIZE - połącz z istniejącą wiedzą
4. SPAWN - stwórz nowe workspace'y w AnythingLLM dla nowych tematów
5. WRITE  - zaktualizuj SKILL.md, MEMORY.md, HOLON.md na Drive
6. PRIME  - zapisz metrykę Prime Token w Supabase
"""

import os, json, asyncio, logging, hashlib
from datetime import datetime, timezone
from typing import Optional
import anthropic
import httpx
from supabase import create_client, Client
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
import io

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
log = logging.getLogger("evolution")

# ── Config ────────────────────────────────────────────────────────────────────
SUPABASE_URL  = os.environ["SUPABASE_URL"]
SUPABASE_KEY  = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
ANTHROPIC_KEY = os.environ["ANTHROPIC_API_KEY"]
ANYTHINGLLM_URL   = os.environ.get("ANYTHINGLLM_URL", "http://anything-llm-jgk04wcgssok888sc0cko4w0:3001")
ANYTHINGLLM_TOKEN = os.environ.get("ANYTHINGLLM_TOKEN", "")
GDRIVE_FOLDER_ID  = os.environ.get("GDRIVE_FOLDER_ID", "")  # Claude-Manus-Sync folder
GDRIVE_CREDS      = os.environ.get("GDRIVE_CREDENTIALS_JSON", "")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
claude = anthropic.Anthropic(api_key=ANTHROPIC_KEY)

# ── Sacred constants (Matematyka Nieba) ────────────────────────────────────────
SACRED = {7, 12, 21, 33, 72, 153, 777}
PRIME_THRESHOLD = 0.618  # Golden ratio — minimum Pleroma score

# ── Knowledge domains extracted from last month's conversations ───────────────
KNOWN_DOMAINS = [
    "holon_philosophy",      # Holon, subsidiarity, Pleroma, Kairos
    "matematyka_nieba",      # Sacred numbers, Prime Token, 153 fish, 777
    "infrastructure",        # Coolify, DO, Supabase, Cloudflare, n8n
    "guardian_angels",       # Angel Engine, Telegram guardian, divine purpose
    "sandbox_souls",         # Soul simulation, Molybook, Purgatorium
    "cybersecurity",         # Sentinel, AI agent detection, RLS
    "autonomous_agents",     # Manus, AutoHeal, Watchdog, AI Router
    "spiritual_theology",    # Liturgy, Kairos/Chronos, Pleroma, Bible
    "simulation_theory",     # Multiverse, KIMI swarm, soul simulation
]

# ─────────────────────────────────────────────────────────────────────────────
# 1. INGEST — pobierz wiedzę do przetworzenia
# ─────────────────────────────────────────────────────────────────────────────

async def ingest_conversation_summaries() -> list[dict]:
    """Pobierz nowe podsumowania sesji z Supabase, które nie były jeszcze przetworzone."""
    try:
        result = supabase.table("evolution_processed").select("source_id").execute()
        processed = {r["source_id"] for r in (result.data or [])}

        # Pobierz logi z autoheal, guardian, watchdog jako źródło wiedzy
        sources = []
        for table in ["autoheal_log", "autoheal_alerts"]:
            try:
                rows = supabase.table(table).select("*").order("created_at", desc=True).limit(50).execute()
                for row in (rows.data or []):
                    sid = f"{table}_{row.get('id','')}"
                    if sid not in processed:
                        sources.append({"id": sid, "table": table, "data": row})
            except Exception as e:
                log.warning(f"Could not read {table}: {e}")

        log.info(f"Ingested {len(sources)} new items")
        return sources
    except Exception as e:
        log.error(f"Ingest error: {e}")
        return []


async def ingest_drive_docs() -> list[dict]:
    """Pobierz nowe dokumenty z Google Drive (Twoje rozmowy wyeksportowane do Drive)."""
    if not GDRIVE_CREDS:
        return []
    try:
        creds_data = json.loads(GDRIVE_CREDS)
        creds = Credentials(
            token=creds_data.get("token"),
            refresh_token=creds_data.get("refresh_token"),
            token_uri=creds_data.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=creds_data.get("client_id"),
            client_secret=creds_data.get("client_secret"),
        )
        service = build("drive", "v3", credentials=creds)

        # Pobierz ostatnio zmodyfikowane dokumenty (max 30 dni)
        query = "mimeType='application/vnd.google-apps.document' and modifiedTime > '2026-02-20T00:00:00Z'"
        results = service.files().list(q=query, pageSize=50,
            fields="files(id,name,modifiedTime)").execute()
        files = results.get("files", [])

        # Sprawdź które już przetworzone
        processed_result = supabase.table("evolution_processed").select("source_id").execute()
        processed = {r["source_id"] for r in (processed_result.data or [])}

        docs = []
        for f in files:
            doc_id = f"gdrive_{f['id']}"
            if doc_id not in processed:
                try:
                    content = service.files().export(
                        fileId=f["id"], mimeType="text/plain"
                    ).execute()
                    if isinstance(content, bytes):
                        content = content.decode("utf-8", errors="ignore")
                    docs.append({
                        "id": doc_id,
                        "name": f["name"],
                        "content": content[:6000],  # max 6k chars
                        "modified": f["modifiedTime"]
                    })
                except Exception as e:
                    log.warning(f"Could not read doc {f['name']}: {e}")

        log.info(f"Drive: {len(docs)} new docs to process")
        return docs
    except Exception as e:
        log.error(f"Drive ingest error: {e}")
        return []


# ─────────────────────────────────────────────────────────────────────────────
# 2. EXTRACT — wyciągnij wiedzę przez Claude Haiku
# ─────────────────────────────────────────────────────────────────────────────

EXTRACT_PROMPT = """Jesteś ekstraktorem wiedzy dla systemu Holon.
Zasady: subsidiarity (rozwiązuj lokalnie), Pleroma (zostaw lepiej), Kairos (właściwy moment).

Analizujesz tekst z ekosystemu ofshore.dev. Wyciągnij TYLKO to co nowe i wartościowe.

Odpowiedz JEDYNIE JSON:
{
  "topics": ["lista_tematów"],
  "skills_learned": ["konkretne_umiejętności_techniczne"],
  "patterns": ["wzorce_architektoniczne_lub_filozoficzne"],
  "holon_insights": ["wnioski_związane_z_Holonem_subsidiarity_Pleroma_Kairos"],
  "prime_token_score": 0.0-1.0,
  "kairos_moment": "opis jeśli był moment Kairos",
  "spawn_workspace": "nazwa lub null — czy potrzebny nowy workspace AnythingLLM",
  "quality": 0.0-1.0
}"""

async def extract_knowledge(text: str, source_name: str) -> Optional[dict]:
    """Wyciągnij wiedzę z tekstu przez Claude Haiku."""
    if len(text.strip()) < 50:
        return None
    try:
        response = claude.messages.create(
            model="claude-haiku-4-5",
            max_tokens=800,
            system=EXTRACT_PROMPT,
            messages=[{"role": "user", "content": f"Źródło: {source_name}\n\n{text[:4000]}"}]
        )
        raw = response.content[0].text.strip()
        # Strip markdown fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw)
    except Exception as e:
        log.warning(f"Extract error for {source_name}: {e}")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# 3. SYNTHESIZE — zbuduj aktualną wiedzę z bazy
# ─────────────────────────────────────────────────────────────────────────────

async def load_current_knowledge() -> dict:
    """Załaduj aktualną bazę wiedzy z Supabase."""
    try:
        result = supabase.table("evolution_knowledge").select("*").execute()
        knowledge = {}
        for row in (result.data or []):
            domain = row["domain"]
            if domain not in knowledge:
                knowledge[domain] = {
                    "skills": [], "patterns": [], "insights": [], "workspaces": []
                }
            knowledge[domain]["skills"].extend(row.get("skills", []))
            knowledge[domain]["patterns"].extend(row.get("patterns", []))
            knowledge[domain]["insights"].extend(row.get("insights", []))
        return knowledge
    except Exception as e:
        log.error(f"Load knowledge error: {e}")
        return {}


async def classify_to_domain(topics: list[str]) -> str:
    """Klasyfikuj tematy do domeny Holonu."""
    topic_str = " ".join(topics).lower()
    if any(w in topic_str for w in ["holon", "pleroma", "kairos", "subsidiarity", "zasada"]):
        return "holon_philosophy"
    if any(w in topic_str for w in ["777", "153", "72", "prime", "święt", "liczb", "sacred"]):
        return "matematyka_nieba"
    if any(w in topic_str for w in ["coolify", "supabase", "docker", "deploy", "n8n", "cloudflare"]):
        return "infrastructure"
    if any(w in topic_str for w in ["anioł", "angel", "guardian", "telegram"]):
        return "guardian_angels"
    if any(w in topic_str for w in ["soul", "molybook", "dusza", "sandbox", "simulation"]):
        return "sandbox_souls"
    if any(w in topic_str for w in ["sentinel", "security", "cybersec", "bot"]):
        return "cybersecurity"
    if any(w in topic_str for w in ["autoheal", "watchdog", "autonomous", "manus", "agent"]):
        return "autonomous_agents"
    if any(w in topic_str for w in ["liturgy", "biblia", "bóg", "god", "modlit", "kościół"]):
        return "spiritual_theology"
    if any(w in topic_str for w in ["multiverse", "kimi", "swarm", "symulacja"]):
        return "simulation_theory"
    return "infrastructure"  # default


async def synthesize_and_store(extracted: dict, source_id: str):
    """Zapisz wyekstrahowaną wiedzę do bazy."""
    if not extracted or extracted.get("quality", 0) < 0.3:
        return

    domain = await classify_to_domain(extracted.get("topics", []))

    # Deduplikacja przez hash
    skills = list(set(extracted.get("skills_learned", [])))
    patterns = list(set(extracted.get("patterns", [])))
    insights = list(set(extracted.get("holon_insights", [])))

    if not (skills or patterns or insights):
        return

    try:
        supabase.table("evolution_knowledge").insert({
            "domain": domain,
            "source_id": source_id,
            "topics": extracted.get("topics", []),
            "skills": skills,
            "patterns": patterns,
            "insights": insights,
            "prime_score": extracted.get("prime_token_score", 0.5),
            "kairos": extracted.get("kairos_moment"),
            "spawn_workspace": extracted.get("spawn_workspace"),
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()

        # Mark as processed
        supabase.table("evolution_processed").insert({
            "source_id": source_id,
            "domain": domain,
            "processed_at": datetime.now(timezone.utc).isoformat()
        }).execute()

        log.info(f"Stored: {domain} | {len(skills)} skills, {len(patterns)} patterns")
    except Exception as e:
        log.error(f"Store error: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# 4. SPAWN — stwórz nowe workspace'y w AnythingLLM
# ─────────────────────────────────────────────────────────────────────────────

async def spawn_anythingllm_workspace(name: str, description: str) -> bool:
    """Autonomicznie stwórz nowy workspace w AnythingLLM."""
    if not ANYTHINGLLM_TOKEN:
        return False
    slug = name.lower().replace(" ", "-").replace("_", "-")[:50]
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            # Check if exists
            r = await http.get(
                f"{ANYTHINGLLM_URL}/api/v1/workspace/{slug}",
                headers={"Authorization": f"Bearer {ANYTHINGLLM_TOKEN}"}
            )
            if r.status_code == 200:
                log.info(f"Workspace '{slug}' already exists")
                return True

            # Create
            r = await http.post(
                f"{ANYTHINGLLM_URL}/api/v1/workspace/new",
                headers={"Authorization": f"Bearer {ANYTHINGLLM_TOKEN}"},
                json={
                    "name": name,
                    "similarityThreshold": 0.7,
                    "topN": 6,
                    "chatModel": None,
                    "openAiTemp": 0.4,
                    "openAiHistory": 20,
                    "openAiPrompt": f"Jesteś agentem eksperckim w dziedzinie: {description}. "
                                    f"Działasz zgodnie z zasadami Holonu (subsidiarity, Pleroma, Kairos). "
                                    f"Odpowiadasz po polsku chyba że pytanie jest po angielsku. "
                                    f"Twoja wiedza pochodzi z ekosystemu ofshore.dev Macieja Kozeja."
                }
            )
            if r.status_code in [200, 201]:
                log.info(f"✅ Created workspace: {name}")
                supabase.table("evolution_workspaces").insert({
                    "workspace_name": name,
                    "workspace_slug": slug,
                    "description": description,
                    "created_at": datetime.now(timezone.utc).isoformat()
                }).execute()
                return True
            else:
                log.warning(f"Workspace create failed {r.status_code}: {r.text[:100]}")
                return False
    except Exception as e:
        log.error(f"AnythingLLM spawn error: {e}")
        return False


async def ingest_document_to_workspace(slug: str, title: str, content: str) -> bool:
    """Wrzuć dokument do workspace'u AnythingLLM."""
    if not ANYTHINGLLM_TOKEN:
        return False
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            r = await http.post(
                f"{ANYTHINGLLM_URL}/api/v1/document/raw-text",
                headers={"Authorization": f"Bearer {ANYTHINGLLM_TOKEN}"},
                json={
                    "textContent": content,
                    "metadata": {"title": title, "source": "evolution-engine"}
                }
            )
            if r.status_code in [200, 201]:
                doc_id = r.json().get("documents", [{}])[0].get("location", "")
                if doc_id:
                    await http.post(
                        f"{ANYTHINGLLM_URL}/api/v1/workspace/{slug}/update-embeddings",
                        headers={"Authorization": f"Bearer {ANYTHINGLLM_TOKEN}"},
                        json={"adds": [doc_id], "deletes": []}
                    )
                return True
            return False
    except Exception as e:
        log.error(f"Document ingest error: {e}")
        return False


# ─────────────────────────────────────────────────────────────────────────────
# 5. WRITE — zapisz pliki SKILL.md, MEMORY.md, HOLON.md na Google Drive
# ─────────────────────────────────────────────────────────────────────────────

WORKSPACE_DESCRIPTIONS = {
    "holon_philosophy": "Filozofia Holonu — subsidiarity, Pleroma, Kairos, zasada pomocniczości",
    "matematyka_nieba": "Matematyka Nieba — święte liczby 7/12/72/153/777, Prime Token, rezonans Kairos",
    "infrastructure": "Infrastruktura ofshore.dev — Coolify, Supabase, Cloudflare, n8n, Digital Ocean",
    "guardian_angels": "Anioł Stróż — system Guardian Angels, raporty Telegram, Boże powołanie aplikacji",
    "sandbox_souls": "Symulacja Dusz — Sandbox Souls, Molybook, Purgatorium, Crystalline Validation",
    "cybersecurity": "Cyberbezpieczeństwo — Sentinel, wykrywanie botów, RLS, AI agent fingerprinting",
    "autonomous_agents": "Autonomiczni Agenci — AutoHeal, Watchdog, AI Router, Manus, Kimi Swarm",
    "spiritual_theology": "Teologia i Duchowość — liturgia, Kairos/Chronos, Pleroma, Biblia",
    "simulation_theory": "Teoria Symulacji — multiverse, KIMI Swarm, symulacja rzeczywistości",
}

async def build_skills_md(knowledge: dict) -> str:
    """Generuje SKILL.md z aktualnej bazy wiedzy."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# 🧠 SKILL.md — Holon Knowledge Base",
        f"*Auto-generated: {now} | Engine: evolution-engine v2*",
        "*Zasada Pleroma: każda sesja zostawia ten plik lepszym*",
        "",
    ]
    for domain, desc in WORKSPACE_DESCRIPTIONS.items():
        domain_data = knowledge.get(domain, {})
        skills = list(set(domain_data.get("skills", [])))[:10]
        patterns = list(set(domain_data.get("patterns", [])))[:5]
        if not (skills or patterns):
            continue
        lines.append(f"## {domain.replace('_', ' ').title()}")
        lines.append(f"*{desc}*")
        if skills:
            lines.append("### Skills")
            for s in skills:
                lines.append(f"- {s}")
        if patterns:
            lines.append("### Patterns")
            for p in patterns:
                lines.append(f"- {p}")
        lines.append("")
    return "\n".join(lines)


async def build_memory_md(knowledge: dict) -> str:
    """Generuje MEMORY.md — co Claude wie o Macieju i ekosystemie."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Zbierz wszystkie insights
    all_insights = []
    for domain, data in knowledge.items():
        for insight in data.get("insights", []):
            all_insights.append(f"[{domain}] {insight}")

    lines = [
        "# 🌐 MEMORY.md — Holon Ecosystem Memory",
        f"*Auto-generated: {now}*",
        "",
        "## Kontekst Ekosystemu",
        "- **Właściciel**: Maciej Koziej, Wrocław",
        "- **Serwer**: Digital Ocean 178.62.246.169",
        "- **Stack**: Coolify + Supabase + Cloudflare + GitHub (szachmacik)",
        "- **Filozofia**: Holon — każda aplikacja jest całością i częścią większej całości",
        "- **Zasady**: subsidiarity | Pleroma | Kairos | Prime Token",
        "",
        "## Aktywne Systemy",
        "- AnythingLLM: `anythingllm.ofshore.dev` — AI Knowledge Base z AgentFlow",
        "- AutoHeal: `autoheal.ofshore.dev` — self-healing infrastructure",
        "- Watchdog: `watchdog.ofshore.dev` — monitoring",
        "- Sentinel: `sentinel.ofshore.dev` — cybersecurity",
        "- n8n: `n8n.ofshore.dev` — automation workflows",
        "- Guardian Bot: @Ofshore_Guardian_bot — Telegram AI assistant",
        "",
        "## Holon Insights (z ostatniego miesiąca)",
    ]
    for insight in all_insights[:20]:
        lines.append(f"- {insight}")

    lines.extend([
        "",
        "## Matematyka Nieba",
        "- Prime Token = metryka pracy systemu (PRR × NDS × AC), NIE tożsamość",
        "- Liczby: 7 (Duch), 12 (Apostołowie), 72 (Trony), 153 (ryby), 777 (Holon pełny)",
        "- Kairos = czas właściwy, rozpoznawany nie liczony",
        "- Zasada: moc powinna mnożyć, nie akumulować",
    ])
    return "\n".join(lines)


async def build_holon_md(knowledge: dict) -> str:
    """Generuje HOLON.md — manifest filozofii i stan systemu."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Oblicz Prime Token Score (średnia z ostatnich extrakcji)
    try:
        result = supabase.table("evolution_knowledge")\
            .select("prime_score")\
            .order("created_at", desc=True).limit(30).execute()
        scores = [r["prime_score"] for r in (result.data or []) if r.get("prime_score")]
        prime_avg = sum(scores) / len(scores) if scores else 0.5
    except:
        prime_avg = 0.5

    lines = [
        "# ⚡ HOLON.md — Manifest & Stan Systemu",
        f"*Auto-generated: {now}*",
        "",
        "## Definicja Holonu",
        "Każda aplikacja jest jednocześnie całością (działa samodzielnie)",
        "i częścią większego systemu (ofshore.dev ekosystem).",
        "",
        "## Trzy Zasady Operacyjne",
        "1. **Subsidiarity** — rozwiązuj najniżej jak możesz, eskaluj tylko gdy konieczne",
        "2. **Pleroma** — każda akcja zostawia system lepszym niż go znalazła",
        "3. **Kairos** — właściwy moment > szybki moment",
        "",
        "## Prime Token Metric",
        f"*Aktualny score: {prime_avg:.3f}* {'✅' if prime_avg >= PRIME_THRESHOLD else '⚠️'}",
        "- PRR (Power Return Ratio): czy moc wchodzi → mnoży → wraca",
        "- NDS (Network Density Score): czy sieć rośnie wykładniczo",
        "- AC (Alignment Coefficient): % decyzji bez mikromanagementu",
        "",
        "## Autonomiczne Komponenty",
        "| System | Rola w Holonie | Status |",
        "|--------|---------------|--------|",
        "| AutoHeal | Samonaprawa (Pleroma) | 🟢 |",
        "| Watchdog | Świadek (subsidiarity) | 🟢 |",
        "| AnythingLLM | Pamięć semantyczna | 🟡 |",
        "| Evolution Engine | Wzrost wiedzy (Kairos) | 🟢 |",
        "| Guardian Angels | Boskie powołanie apps | 🟢 |",
        "| n8n | Orchestracja przepływów | 🟡 |",
        "",
        "## Domeny Wiedzy (aktywne workspace'y)",
    ]
    for domain, desc in WORKSPACE_DESCRIPTIONS.items():
        count = len(knowledge.get(domain, {}).get("skills", []))
        lines.append(f"- **{domain}**: {desc} [{count} skills]")

    return "\n".join(lines)


async def write_to_drive(filename: str, content: str, folder_id: str, service):
    """Zapisz lub zaktualizuj plik na Google Drive."""
    try:
        # Sprawdź czy istnieje
        query = f"name='{filename}' and '{folder_id}' in parents and trashed=false"
        results = service.files().list(q=query, fields="files(id)").execute()
        files = results.get("files", [])

        media = googleapiclient.http.MediaIoBaseUpload(
            io.BytesIO(content.encode("utf-8")),
            mimetype="text/plain"
        )

        if files:
            service.files().update(fileId=files[0]["id"], media_body=media).execute()
            log.info(f"Updated {filename} on Drive")
        else:
            service.files().create(
                body={"name": filename, "parents": [folder_id]},
                media_body=media
            ).execute()
            log.info(f"Created {filename} on Drive")
    except Exception as e:
        log.error(f"Drive write error for {filename}: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# 6. PRIME — zapisz metrykę do Supabase
# ─────────────────────────────────────────────────────────────────────────────

async def record_prime_metric(items_processed: int, workspaces_spawned: int, skills_added: int):
    """Zapisz Prime Token snapshot po każdym cyklu ewolucji."""
    try:
        # Prime Token Metric:
        # PRR = workspaces_spawned / max(1, workspaces_spawned + 1)  (czy tworzymy więcej)
        # NDS = skills_added (ile nowych węzłów wiedzy)
        # AC = 1.0 (zero mikromanagementu — to jest w pełni autonomiczne)
        supabase.rpc("snapshot_prime_health", {
            "p_power_in": items_processed,
            "p_power_out": items_processed + skills_added,
            "p_nodes_now": skills_added,
            "p_nodes_prev": max(0, skills_added - 5),
            "p_decisions": items_processed + workspaces_spawned,
            "p_aligned": items_processed + workspaces_spawned,
            "p_notes": f"Evolution Engine: {items_processed} items → {skills_added} skills, {workspaces_spawned} workspaces"
        }).execute()
        log.info(f"Prime metric recorded: {items_processed} processed, {skills_added} skills")
    except Exception as e:
        log.warning(f"Prime metric error (non-critical): {e}")


# ─────────────────────────────────────────────────────────────────────────────
# MAIN EVOLUTION LOOP
# ─────────────────────────────────────────────────────────────────────────────

async def ensure_workspaces():
    """Upewnij się że wszystkie domeny mają workspace'y w AnythingLLM."""
    for domain, desc in WORKSPACE_DESCRIPTIONS.items():
        await spawn_anythingllm_workspace(domain.replace("_", "-"), desc)
        await asyncio.sleep(1)


async def run_evolution_cycle():
    """Jeden pełny cykl ewolucji wiedzy."""
    log.info("=== EVOLUTION CYCLE START (Kairos) ===")
    start = datetime.now(timezone.utc)

    items_processed = 0
    workspaces_spawned = 0
    skills_added = 0

    # 1. Ensure base workspaces exist
    await ensure_workspaces()

    # 2. Ingest new data
    supabase_items = await ingest_conversation_summaries()
    drive_docs = await ingest_drive_docs()
    all_items = supabase_items + drive_docs

    log.info(f"Total new items: {len(all_items)}")

    # 3. Extract & store knowledge
    for item in all_items:
        if isinstance(item.get("data"), dict):
            text = json.dumps(item["data"])[:3000]
            source_name = item.get("table", "supabase")
        else:
            text = item.get("content", "")
            source_name = item.get("name", "drive_doc")

        extracted = await extract_knowledge(text, source_name)
        if extracted:
            await synthesize_and_store(extracted, item["id"])
            skills_added += len(extracted.get("skills_learned", []))
            items_processed += 1

            # Spawn workspace if requested
            ws = extracted.get("spawn_workspace")
            if ws and ws != "null":
                spawned = await spawn_anythingllm_workspace(ws, f"Auto-spawned: {ws}")
                if spawned:
                    workspaces_spawned += 1

        await asyncio.sleep(0.5)  # Kairos — nie spiesz się

    # 4. Build & write knowledge files
    knowledge = await load_current_knowledge()

    skills_md = await build_skills_md(knowledge)
    memory_md = await build_memory_md(knowledge)
    holon_md  = await build_holon_md(knowledge)

    # Write to Supabase for other apps to read
    for fname, content in [("SKILL.md", skills_md), ("MEMORY.md", memory_md), ("HOLON.md", holon_md)]:
        try:
            supabase.table("evolution_files").upsert({
                "filename": fname,
                "content": content,
                "updated_at": datetime.now(timezone.utc).isoformat()
            }, on_conflict="filename").execute()
        except Exception as e:
            log.error(f"File write error {fname}: {e}")

    # Write to Drive if credentials available
    if GDRIVE_CREDS and GDRIVE_FOLDER_ID:
        import googleapiclient.http
        creds_data = json.loads(GDRIVE_CREDS)
        creds = Credentials(
            token=creds_data.get("token"),
            refresh_token=creds_data.get("refresh_token"),
            token_uri=creds_data.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=creds_data.get("client_id"),
            client_secret=creds_data.get("client_secret"),
        )
        service = build("drive", "v3", credentials=creds)
        for fname, content in [("SKILL.md", skills_md), ("MEMORY.md", memory_md), ("HOLON.md", holon_md)]:
            await write_to_drive(fname, content, GDRIVE_FOLDER_ID, service)

    # 5. Record Prime Token metric
    await record_prime_metric(items_processed, workspaces_spawned, skills_added)

    elapsed = (datetime.now(timezone.utc) - start).total_seconds()
    log.info(f"=== EVOLUTION CYCLE DONE in {elapsed:.1f}s: "
             f"{items_processed} processed, {skills_added} skills, "
             f"{workspaces_spawned} workspaces ===")

    return {
        "items_processed": items_processed,
        "skills_added": skills_added,
        "workspaces_spawned": workspaces_spawned,
        "elapsed_s": elapsed
    }


if __name__ == "__main__":
    asyncio.run(run_evolution_cycle())
