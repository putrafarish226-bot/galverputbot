import asyncio
import json
import os
from pathlib import Path
from aiohttp import web
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

BASE_DIR = Path(__file__).resolve().parent
STOK_FILE = BASE_DIR / "stok.json"
TOKEN = os.getenv("BOT_TOKEN")

TEKS_UTAMA = (
    "Selamat datang ke *Galver Put Shop*!\n"
    "Pilih menu di bawah untuk melihat stok atau membuat tempahan."
)


def muat_stok() -> dict:
    if not STOK_FILE.exists():
        return {}
    with open(STOK_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def papan_utama() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Lihat Stok", callback_data="stok")],
            [InlineKeyboardButton("Beli Akun", callback_data="beli")],
        ]
    )


def papan_beli() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("1 Akun", callback_data="pkg_1"),
                InlineKeyboardButton("3 Akun", callback_data="pkg_3"),
                InlineKeyboardButton("5 Akun", callback_data="pkg_5"),
            ],
            [InlineKeyboardButton("« Menu Utama", callback_data="utama")],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    stok = muat_stok()
    jumlah = stok.get("jumlah", "Tidak ditetapkan")
    teks = f"{TEKS_UTAMA}\n\nStok semasa: *{jumlah}*"
    await update.message.reply_text(
        teks, parse_mode="Markdown", reply_markup=papan_utama()
    )


async def on_klik(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()

    data = query.data or ""
    stok = muat_stok()

    if data == "utama":
        jumlah = stok.get("jumlah", "Tidak ditetapkan")
        await query.edit_message_text(
            f"{TEKS_UTAMA}\n\nStok semasa: *{jumlah}*",
            parse_mode="Markdown",
            reply_markup=papan_utama(),
        )
    elif data == "beli":
        await query.edit_message_text(
            "Pilih pakej pembelian:", reply_markup=papan_beli()
        )
    elif data == "stok":
        foto = BASE_DIR / "banner.jpg"
        caption = f"Stok Galver Put Shop: {stok.get('jumlah', 'Tidak ditetapkan')}"
        if foto.exists() and query.message:
            with open(foto, "rb") as img:
                await query.message.reply_photo(photo=img, caption=caption)
        elif query.message:
            await query.message.reply_text(caption)
    elif data.startswith("pkg_"):
        qty = data.split("_", 1)[1]
        if query.message:
            await query.message.reply_text(
                f"Paket {qty} akun dipilih.\nSila hubungi admin untuk proses bayaran."
            )


async def mula_web_server() -> web.AppRunner:
    async def health(request: web.Request) -> web.Response:
        return web.Response(text="OK")

    app_web = web.Application()
    app_web.router.add_get("/", health)
    app_web.router.add_get("/healthz", health)

    runner = web.AppRunner(app_web)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    return runner


async def main() -> None:
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN tiada dalam Environment Variables.")

    runner = await mula_web_server()

    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(on_klik))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    try:
        await asyncio.Event().wait()
    finally:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
