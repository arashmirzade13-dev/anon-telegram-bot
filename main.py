import os
import json
import random
import string
from typing import Dict, Any

from flask import Flask, request
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "8830329931:AAFSmHvz7nzy7cU8dUPkXEAyIfz5gOuxDNw")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "5534531109"))
DATA_FILE = "data.json"

STATE_NONE = "none"
STATE_WAITING_NAME = "waiting_name"

db: Dict[str, Any] = {"users": {}, "code_to_user": {}, "threads": {}}


def load_db():
    global db
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            db = json.load(f)
    except FileNotFoundError:
        pass


def save_db():
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def get_user(u_id: int) -> Dict[str, Any]:
    suid = str(u_id)
    if suid not in db["users"]:
        code = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
        while code in db["code_to_user"]:
            code = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))

        db["users"][suid] = {
            "mode": "anon",
            "display_name": "",
            "code": code,
            "state": STATE_NONE,
        }
        db["code_to_user"][code] = u_id
        save_db()
    return db["users"][suid]


def visible_sender_name(u_id: int) -> str:
    user = get_user(u_id)
    if user["mode"] == "display" and user["display_name"].strip():
        return user["display_name"].strip()
    return f"کاربر #{user['code']}"


# --- Telegram handlers ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    get_user(u.id)

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("ناشناس موندن", callback_data="mode:anon")],
        [InlineKeyboardButton("ثبت اسم نمایشی", callback_data="mode:display")],
    ])
    await update.message.reply_text(
        "سلام!\nمی‌خوای اسم نمایشی داشته باشی یا ناشناس بمونی؟",
        reply_markup=kb
    )


async def on_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    u_id = query.from_user.id
    user = get_user(u_id)

    mode = query.data.split(":")[1]
    if mode == "anon":
        user["mode"] = "anon"
        user["display_name"] = ""
        user["state"] = STATE_NONE
        save_db()
        await query.edit_message_text(
            "اوکی. از این به بعد ناشناس هستی.\nهر پیامی بفرستی برای ادمین ارسال میشه."
        )
    else:
        user["mode"] = "display"
        user["state"] = STATE_WAITING_NAME
        save_db()
        await query.edit_message_text("اسم نمایشی‌ات رو بفرست (مثلاً: علی/مریم/…):")


async def on_user_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    u_id = msg.from_user.id
    user = get_user(u_id)

    if user["state"] == STATE_WAITING_NAME:
        name = (msg.text or "").strip()
        if len(name) < 2:
            await msg.reply_text("اسم خیلی کوتاهه. دوباره بفرست:")
            return
        user["display_name"] = name[:32]
        user["state"] = STATE_NONE
        save_db()
        await msg.reply_text(
            f"ثبت شد: {user['display_name']}\nحالا هر پیامی بفرستی برای ادمین ارسال میشه."
        )
        return

    sender = visible_sender_name(u_id)
    thread_id = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    db["threads"][thread_id] = u_id
    save_db()

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("پاسخ دادن", callback_data=f"reply:{thread_id}")]
    ])

    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=f"پیام جدید از {sender}:\n\n{msg.text}",
        reply_markup=kb
    )
    await msg.reply_text("پیامت ارسال شد. اگر ادمین جواب بده همینجا دریافت می‌کنی.")


async def on_reply_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        await query.answer("اجازه نداری.", show_alert=True)
        return

    thread_id = query.data.split(":")[1]
    u_id = db["threads"].get(thread_id)
    if not u_id:
        await query.message.reply_text("این مکالمه پیدا نشد/منقضی شده.")
        return

    context.user_data["reply_to_user_id"] = u_id
    await query.message.reply_text("متن پاسخ رو بفرست:")


async def on_admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    target = context.user_data.get("reply_to_user_id")
    if not target:
        return

    text = update.message.text or ""
    await context.bot.send_message(chat_id=target, text=f"پاسخ ادمین:\n\n{text}")
    await update.message.reply_text("ارسال شد.")
    context.user_data["reply_to_user_id"] = None


# --- Webhook server ---
app = Flask(__name__)
application = Application.builder().token(BOT_TOKEN).build()

application.add_handler(CommandHandler("start", start))
application.add_handler(CallbackQueryHandler(on_mode, pattern=r"^mode:"))
application.add_handler(CallbackQueryHandler(on_reply_button, pattern=r"^reply:"))
application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.User(ADMIN_ID), on_admin_text))
application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_user_text))


@app.post("/webhook")
def webhook():
    update = Update.de_json(request.get_json(force=True), application.bot)
    application.update_queue.put_nowait(update)
    return "OK"


@app.get("/")
def home():
    return "OK"


if __name__ == "__main__":
    load_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))