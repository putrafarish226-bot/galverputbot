import json
import os
from pathlib import Path
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ApplicationBuilder, CallbackQueryHandler, CommandHandler, ContextTypes

TOKEN = os.environ["BOT_TOKEN"]
BASE_DIR = Path(__file__).parent


def muat_stok() -> dict:
    with open(BASE_DIR / "stok.json", "r", encoding="utf-8") as f:
        return json.load(f)


def teks_start(s: dict) -> str:
    r = s["rarity"]
    return (
        "Galver Put Shop\n"
        "━━━━━━━━━━━━━━\n"
        f"📦 Stok tersedia: {s['total_akun']} akun\n"
        f"🦸 Total hero: {s['total_hero']}\n"
        f"🎨 Total skin: {s['total_skin']}\n"
        f"├─ Common — {r['Common']}\n"
        f"├─ Exceptional — {r['Exceptional']}\n"
        f"├─ Deluxe — {r['Deluxe']}\n"
        f"├─ Exquisite — {r['Exquisite']}\n"
        f"├─ Grand — {r['Grand']}\n"
        f"└─ Supreme — {r['Supreme']}\n"
        "━━━━━━━━━━━━━━\n"
        "🎲 Akun dijual dalam paket acak.\n"
        "Pilih paket → bayar → konfirmasi admin → akun dikirim."
    )


def butang_utama() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 Beli Paket", callback_data="beli")],
        [InlineKeyboardButton("📊 Cek Stok", callback_data="stok")],
    ])


def butang_paket() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Paket Kecil · 10 akun", callback_data="pkg_10")],
        [InlineKeyboardButton("Paket Sedang · 20 akun", callback_data="pkg_20")],
        [InlineKeyboardButton("« Menu Utama", callback_data="utama")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    s = muat_stok()
    await update.message.reply_text(teks_start(s), reply_markup=butang_utama())


async def on_klik(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    s = muat_stok()

    if q.data == "utama":
        await q.edit_message_text(teks_start(s), reply_markup=butang_utama())
    elif q.data == "beli":
        await q.edit_message_text("Pilih paket di bawah:", reply_markup=butang_paket())
    elif q.data == "stok":
        foto = BASE_DIR / "banner.jpg"
        if foto.exists():
            with open(foto, "rb") as img:
                await q.message.reply_photo(photo=img, caption=teks_start(s))
        else:
            await q.message.reply_text(teks_start(s))
    elif q.data.startswith("pkg_"):
        qty = q.data.split("_")[1]
        await q.message.reply_text(
            f"Paket {qty} akun dipilih.\nSila bayar dan hantar bukti kepada admin untuk pengesahan."
        )

  
async def main():
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    try:
        await asyncio.Event().wait()
    finally:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
