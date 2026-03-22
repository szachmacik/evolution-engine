"""
Kairos Scheduler — uruchamia ewolucję o właściwym czasie.
Zasada: nie co minutę, ale kiedy ma sens (Kairos, nie Chronos).
"""
import asyncio, os, logging
from datetime import datetime, timezone
from evolve import run_evolution_cycle

log = logging.getLogger("scheduler")

# Harmonogram Kairos (godziny UTC kiedy warto ewoluować)
# 04:00 UTC = 06:00 PL — przed nowym dniem
# 12:00 UTC = 14:00 PL — południe
# 22:00 UTC = 00:00 PL — koniec dnia (archiwizacja)
KAIROS_HOURS_UTC = {4, 12, 22}

async def kairos_scheduler():
    """Uruchamia ewolucję o Kairos godzinach, sprawdza co 5 minut."""
    log.info("Kairos Scheduler started")
    last_run_hour = -1

    while True:
        now = datetime.now(timezone.utc)
        hour = now.hour

        if hour in KAIROS_HOURS_UTC and hour != last_run_hour:
            log.info(f"⚡ KAIROS MOMENT: {now.strftime('%H:%M UTC')} — starting evolution")
            try:
                result = await run_evolution_cycle()
                last_run_hour = hour
                log.info(f"Evolution done: {result}")
            except Exception as e:
                log.error(f"Evolution error: {e}")

        # Also check if manual trigger was requested
        try:
            from supabase import create_client
            sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
            result = sb.table("evolution_triggers")\
                .select("*").eq("status", "pending").limit(1).execute()
            if result.data:
                trigger = result.data[0]
                log.info(f"Manual trigger: {trigger.get('reason')}")
                sb.table("evolution_triggers").update({"status": "running"})\
                    .eq("id", trigger["id"]).execute()
                await run_evolution_cycle()
                sb.table("evolution_triggers").update({"status": "done"})\
                    .eq("id", trigger["id"]).execute()
        except Exception as e:
            pass  # Non-critical

        await asyncio.sleep(300)  # Check every 5 minutes


if __name__ == "__main__":
    asyncio.run(kairos_scheduler())
