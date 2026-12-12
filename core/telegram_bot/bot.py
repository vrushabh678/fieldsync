import logging
import os
import re
import httpx
from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
MANAGER_CHAT_ID = int(os.environ["MANAGER_CHAT_ID"])
DJANGO_BASE_URL = os.environ["DJANGO_BASE_URL"].rstrip("/")
AUTOMATION_SERVICE_KEY = os.environ["AUTOMATION_SERVICE_KEY"]

CALLBACK_RE = re.compile(r"^decision:(approve|reject):(\d+)$")


async def handle_decision(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or query.data is None:
        return

    # Reject taps from anyone outside the authorized manager chat
    if update.effective_chat is None or update.effective_chat.id != MANAGER_CHAT_ID:
        await query.answer("Unauthorized.", show_alert=True)
        return

    match = CALLBACK_RE.match(query.data)
    if not match:
        await query.answer("Invalid action.", show_alert=True)
        return

    decision, visit_id = match.group(1), match.group(2)
    user = update.effective_user
    reviewer = f"telegram:{user.id}:@{user.username or 'manager'}"

    await query.answer(f"Submitting {decision} for Visit #{visit_id}...")

    url = f"{DJANGO_BASE_URL}/api/internal/visits/{visit_id}/decision/"
    headers = {"X-Service-Key": AUTOMATION_SERVICE_KEY}
    payload = {"decision": decision, "reviewer": reviewer}

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        logger.exception("Failed calling Django decision endpoint")
        await query.message.reply_text(f"⚠️ Network error updating Visit #{visit_id}: {exc}")
        return

    data = resp.json()
    base_html = query.message.text_html or ""

    if resp.status_code == 200:
        verdict_badge = "✅ <b>APPROVED (Visit Completed)</b>" if decision == "approve" else "❌ <b>REJECTED (Fraud Confirmed)</b>"
        note = " (already recorded)" if data.get("already_decided") else ""
        await query.edit_message_text(
            text=f"{base_html}\n\n{verdict_badge}{note}\n<i>Reviewed by {reviewer}</i>",
            parse_mode="HTML",
            reply_markup=None,
        )
    elif resp.status_code == 409:
        current = data.get("visit", {}).get("review_status", "unknown")
        await query.edit_message_text(
            text=f"{base_html}\n\nℹ️ <b>Already finalized as:</b> {current}",
            parse_mode="HTML",
            reply_markup=None,
        )
    else:
        await query.message.reply_text(f"⚠️ Django returned HTTP {resp.status_code}: {data}")


def main() -> None:
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CallbackQueryHandler(handle_decision, pattern=CALLBACK_RE))
    logger.info("FieldSync Telegram Approval Bot polling...")
    app.run_polling(allowed_updates=["callback_query"], drop_pending_updates=True)


if __name__ == "__main__":
    main()