import asyncio
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from aiohttp import web
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BASE_DIR = Path(__file__).resolve().parent
STOK_FILE = BASE_DIR / "stok.json"
BOT_USERNAME = os.getenv("BOT_USERNAME", "galvermlbot").strip().lstrip("@")
TOKEN = os.getenv("BOT_TOKEN", "").strip()
QR_URL = os.getenv("QR_URL", "").strip()
UNLIMITED_STOCK = os.getenv("UNLIMITED_STOCK", "1").strip() == "1"

try:
    ADMIN_ID = int(os.getenv("ADMIN_ID", "8432300106").strip())
except ValueError:
    ADMIN_ID = 8432300106

PAKET = {
    "kecil": ("Paket Kecil", 10, 2.00),
    "sedang": ("Paket Sedang", 20, 4.00),
    "besar": ("Paket Besar", 100, 15.00),
    "boros": ("Paket Boros", 200, 30.00),
}

ORDERS: dict[str, dict] = {}
ORDER_COUNTER = 0
LAST_BUYER_ID: int | None = None
ADMIN_PENDING_TARGET: int | None = None
TZ_MY = timezone(timedelta(hours=8))


def muat_stok() -> dict:
    if not STOK_FILE.exists():
        return {"akun": []}
    try:
        with open(STOK_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {"akun": []}
    if not isinstance(data, dict) or not isinstance(data.get("akun"), list):
        return {"akun": []}
    return data


def simpan_stok(data: dict) -> None:
    try:
        with open(STOK_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def teks_utama() -> str:
    return (
        f"Galver Put Shop (@{BOT_USERNAME})\n"
        "--------------\n"
        "Stok tersedia: infinity akun\n"
        "DROP CHANGE SKIN\n"
        "  |- Common - 100%\n"
        "  |- Exceptional - 100%\n"
        "  |- Deluxe - 70%\n"
        "  |- Exquisite - 50%\n"
        "  |- Grand - 20%\n"
        "  `- Supreme - 10%\n"
        "--------------\n"
        "Akun dijual dalam paket acak.\n"
        "Pilih paket -> bayar -> hantar ss resit -> akun dikirim."
    )


def papan_utama() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Beli Akun", callback_data="beli")]]
    )


def papan_paket() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Paket Kecil - 10 akun - RM2", callback_data="pkg_kecil")],
            [InlineKeyboardButton("Paket Sedang - 20 akun - RM4", callback_data="pkg_sedang")],
            [InlineKeyboardButton("Paket Besar - 100 akun - RM15", callback_data="pkg_besar")],
            [InlineKeyboardButton("Paket Boros - 200 akun - RM30", callback_data="pkg_boros")],
            [InlineKeyboardButton("Custom - min 6 - RM0.20/akun", callback_data="pkg_custom")],
            [InlineKeyboardButton("Menu Utama", callback_data="utama")],
        ]
    )


def papan_admin_order(order_id: str, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Approve & Hantar", callback_data=f"ok_{order_id}"),
                InlineKeyboardButton("Tolak", callback_data=f"no_{order_id}"),
            ],
            [
                InlineKeyboardButton("Hantar Fail ke Pembeli", callback_data=f"send_{user_id}"),
                InlineKeyboardButton(
                    "Isi /hantar ID",
                    switch_inline_query_current_chat=f"/hantar {user_id} ",
                ),
            ],
        ]
    )


async def hantar_payload_ke_pembeli(
    context: ContextTypes.DEFAULT_TYPE,
    target_id: int,
    source_msg,
    catatan: str = "",
) -> None:
    order_terakhir = None
    for oid in reversed(list(ORDERS.keys())):
        if ORDERS[oid]["user_id"] == target_id:
            order_terakhir = (oid, ORDERS[oid])
            break

    if order_terakhir:
        oid, od = order_terakhir
        ringkasan = (
            f"Pembayaran Order #{oid} disahkan!\n"
            f"Ringkasan Order #{oid}\n"
            f"- Paket: {od['nama_paket']}\n"
            f"- Jumlah: {od['qty']} akun\n"
            f"- Bayaran: {od['bayar']}"
        )
        od["status"] = "selesai"
    else:
        ringkasan = f"Fail/akaun daripada admin (@{BOT_USERNAME}):"

    if catatan:
        ringkasan += f"\nCatatan: {catatan}"

    await context.bot.send_message(chat_id=target_id, text=ringkasan)
    await source_msg.copy(chat_id=target_id)
    await context.bot.send_message(
        chat_id=target_id,
        text=(
            "Segera login dan ganti data akun (email/password baru) ya. Terima kasih!\n\n"
            "SEBARANG PERTANYAAN BOLEH CHAT PUTT\n"
            "@putradaniall\n"
            "wa.me/60106674787"
        ),
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global ADMIN_PENDING_TARGET
    msg = update.message
    user = update.effective_user
    if not msg or not user:
        return

    context.user_data["menunggu_custom"] = False

    if user.id == ADMIN_ID and context.args:
        arg = context.args[0].strip()
        if arg.startswith("-(") and arg.endswith(")") and arg[2:-1].isdigit():
            ADMIN_PENDING_TARGET = int(arg[2:-1])
            await msg.reply_text(
                f"Target hantar fail diset ke {ADMIN_PENDING_TARGET}. "
                "Hantar fail/teks sekarang (atau /batal)."
            )
            return
        if arg.startswith("-") and arg[1:].isdigit():
            ADMIN_PENDING_TARGET = int(arg[1:])
            await msg.reply_text(
                f"Target hantar fail diset ke {ADMIN_PENDING_TARGET}. "
                "Hantar fail/teks sekarang (atau /batal)."
            )
            return

    await msg.reply_text(teks_utama(), reply_markup=papan_utama())


async def batal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global ADMIN_PENDING_TARGET
    if not update.message or not update.effective_user:
        return
    context.user_data["menunggu_custom"] = False
    if update.effective_user.id == ADMIN_ID and ADMIN_PENDING_TARGET is not None:
        ADMIN_PENDING_TARGET = None
        await update.message.reply_text("Mod hantar fail dibatalkan.")
        return
    await update.message.reply_text("Mod custom dibatalkan.", reply_markup=papan_utama())


async def senarai_order(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Akses admin sahaja.")
        return
    if not ORDERS:
        info_last = f"\nPembeli terakhir: <code>{LAST_BUYER_ID}</code>" if LAST_BUYER_ID else ""
        await update.message.reply_text(
            f"Belum ada order aktif.{info_last}", parse_mode=ParseMode.HTML
        )
        return
    baris = [
        f"- Order #{oid} - ID: <code>{od['user_id']}</code> ({od['nama_paket']}, {od['status']})"
        for oid, od in list(ORDERS.items())[-10:]
    ]
    extra = f"\nPembeli terakhir: <code>{LAST_BUYER_ID}</code>" if LAST_BUYER_ID else ""
    await update.message.reply_text(
        "Order Terkini:\n" + "\n".join(baris) + extra, parse_mode=ParseMode.HTML
    )


async def hantar_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    user = update.effective_user
    if not msg or not user:
        return
    if user.id != ADMIN_ID:
        await msg.reply_text("Akses admin sahaja.")
        return
    if not msg.reply_to_message:
        await msg.reply_text("Sila reply fail atau mesej yang nak dihantar kepada pembeli.")
        return
    if not context.args or not context.args[0].isdigit():
        await msg.reply_text("Wajib guna: reply fail dengan /hantar <user_id> [catatan]")
        return

    target_id = int(context.args[0])
    catatan = " ".join(context.args[1:]).strip()

    try:
        await hantar_payload_ke_pembeli(context, target_id, msg.reply_to_message, catatan)
        await msg.reply_text(f"Teks & fail berjaya dihantar ke user {target_id}.")
    except Exception:
        await msg.reply_text(f"Gagal hantar ke user {target_id}. Pastikan user pernah /start bot.")


async def teks_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global ADMIN_PENDING_TARGET
    msg = update.message
    user = update.effective_user
    if not msg or not msg.text or not user:
        return

    if user.id == ADMIN_ID and ADMIN_PENDING_TARGET is not None:
        target_id = ADMIN_PENDING_TARGET
        ADMIN_PENDING_TARGET = None
        try:
            await hantar_payload_ke_pembeli(context, target_id, msg)
            await msg.reply_text(f"Mesej berjaya dihantar ke user {target_id}.")
        except Exception:
            await msg.reply_text(f"Gagal hantar ke user {target_id}. Pastikan user pernah /start bot.")
        return

    if context.user_data.get("menunggu_custom"):
        raw = msg.text.strip()
        if not raw.isdigit():
            await msg.reply_text("Masukkan nombor bulat yang sah (minimum 6 akun).")
            return
        qty = int(raw)
        if qty < 6:
            await msg.reply_text(
                "Custom wajib 6 akun ke atas. Sila taip semula jumlah (atau /batal)."
            )
            return
        context.user_data["menunggu_custom"] = False
        total = round(qty * 0.20, 2)
        await buat_order(update, context, f"Custom ({qty} akun)", qty, total)


async def fail_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global LAST_BUYER_ID, ADMIN_PENDING_TARGET
    msg = update.message
    user = update.effective_user
    if not msg or not user:
        return

    if user.id == ADMIN_ID:
        if ADMIN_PENDING_TARGET is not None:
            target_id = ADMIN_PENDING_TARGET
            ADMIN_PENDING_TARGET = None
            try:
                await hantar_payload_ke_pembeli(context, target_id, msg)
                await msg.reply_text(f"Fail berjaya dihantar ke user {target_id}.")
            except Exception:
                await msg.reply_text(f"Gagal hantar ke user {target_id}. Pastikan user pernah /start bot.")
            return

        hint_id = f" {LAST_BUYER_ID}" if LAST_BUYER_ID else " <user_id>"
        await msg.reply_text(
            f"Fail diterima. Reply fail ini dengan /hantar{hint_id} untuk hantar ke pembeli."
        )
        return

    LAST_BUYER_ID = user.id

    order_terakhir = None
    for oid in reversed(list(ORDERS.keys())):
        if ORDERS[oid]["user_id"] == user.id:
            order_terakhir = (oid, ORDERS[oid])
            break

    if order_terakhir and order_terakhir[1]["status"] == "pending":
        order_terakhir[1]["status"] = "menunggu_admin"

    if ADMIN_ID:
        label = f"@{user.username}" if user.username else str(user.id)
        if order_terakhir:
            oid, od = order_terakhir
            info_order = (
                f"Order #{oid} - {od['nama_paket']} ({od['qty']} akun - {od['bayar']})\n"
            )
            kb_admin = papan_admin_order(oid, user.id)
        else:
            info_order = ""
            kb_admin = InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("Hantar Fail ke Pembeli", callback_data=f"send_{user.id}")],
                    [
                        InlineKeyboardButton(
                            "Isi /hantar ID",
                            switch_inline_query_current_chat=f"/hantar {user.id} ",
                        )
                    ],
                ]
            )

        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"Screenshot resit dari {label} (ID: <code>{user.id}</code>)\n"
                    f"{info_order}"
                    f"Hantar fail/akaun: reply + <code>/hantar {user.id}</code>"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=kb_admin,
            )
            await msg.copy(chat_id=ADMIN_ID)
        except Exception:
            await msg.reply_text("Gagal hantar screenshot resit ke admin. Semak ADMIN_ID.")
            return

    await msg.reply_text(
        "Screenshot resit telah diterima dan dihantar ke admin. Sila tunggu pengesahan."
    )


async def buat_order(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    nama_paket: str,
    qty: int,
    harga_asas: float,
) -> None:
    global ORDER_COUNTER, LAST_BUYER_ID
    user = update.effective_user
    if not user:
        return

    if user.id != ADMIN_ID:
        LAST_BUYER_ID = user.id

    stok = muat_stok()
    if not UNLIMITED_STOCK and len(stok["akun"]) < qty:
        msg = f"Stok tidak cukup (baki: {len(stok['akun'])} akun)."
        if update.callback_query and update.callback_query.message:
            await update.callback_query.message.reply_text(msg)
        elif update.message:
            await update.message.reply_text(msg)
        return

    ORDER_COUNTER += 1
    order_id = str(ORDER_COUNTER)
    bayar_persis = round(harga_asas, 2)
    tamat = (datetime.now(TZ_MY) + timedelta(minutes=10)).strftime("%H:%M")

    ORDERS[order_id] = {
        "user_id": user.id,
        "username": user.username or "",
        "nama_paket": nama_paket,
        "qty": qty,
        "bayar": f"RM {bayar_persis:.2f}",
        "status": "pending",
    }

    teks = (
        f"Order #{order_id} - @{BOT_USERNAME}\n"
        "--------------\n"
        f"Paket: {nama_paket}\n"
        f"Isi: {qty} akun acak\n"
        f"Harga asas: RM {harga_asas:.2f}\n"
        f"Bayar persis: RM {bayar_persis:.2f}\n\n"
        "Kaedah: Touch 'n Go eWallet / DuitNow QR\n"
        "Penama: PUTRA MUHAMMAD DANIAL FARISH BIN MOHD SHAHRIL\n"
        "Selepas bayar, terus hantar screenshot resit di chat ini (tak wajib tekan butang).\n"
        f"Berlaku 10 minit (hingga {tamat} MYT).\n"
        "Akun diagih selepas disahkan."
    )
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Saya Dah Bayar", callback_data=f"paid_{order_id}")],
            [InlineKeyboardButton("Menu Utama", callback_data="utama")],
        ]
    )

    target = update.callback_query.message if update.callback_query else update.message
    if not target:
        return

    if QR_URL:
        try:
            await target.reply_photo(photo=QR_URL, caption=teks, reply_markup=kb)
            return
        except Exception:
            pass
    await target.reply_text(teks, reply_markup=kb)


async def on_klik(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global ADMIN_PENDING_TARGET
    query = update.callback_query
    if not query or not query.message:
        return
    await query.answer()
    data = query.data or ""

    if data == "utama":
        context.user_data["menunggu_custom"] = False
        try:
            await query.edit_message_text(teks_utama(), reply_markup=papan_utama())
        except Exception:
            await query.message.reply_text(teks_utama(), reply_markup=papan_utama())

    elif data == "beli":
        teks = (
            "Pilih Paket\n"
            "--------------\n"
            "Akun diberikan acak dari stok."
        )
        try:
            await query.edit_message_text(teks, reply_markup=papan_paket())
        except Exception:
            await query.message.reply_text(teks, reply_markup=papan_paket())

    elif data == "pkg_custom":
        context.user_data["menunggu_custom"] = True
        await query.message.reply_text(
            "Taip jumlah akun yang awak nak (minimum 6 akun, RM 0.20/akun):"
        )

    elif data.startswith("pkg_"):
        key = data.split("_", 1)[1]
        if key in PAKET:
            nama, qty, harga = PAKET[key]
            await buat_order(update, context, nama, qty, harga)

    elif data.startswith("paid_"):
        order_id = data.split("_", 1)[1]
        order = ORDERS.get(order_id)
        if not order or order["status"] != "pending":
            await query.message.reply_text("Order tidak ditemui atau sudah diproses.")
            return
        order["status"] = "menunggu_admin"
        await query.message.reply_text(
            f"Order #{order_id} diterima!\n"
            f"Bot: @{BOT_USERNAME}\n"
            f"Paket: {order['nama_paket']} ({order['qty']} akun)\n"
            f"Jumlah: {order['bayar']}\n"
            "Sila hantar screenshot resit pembayaran di chat ini sekarang.\n"
            "Status: Menunggu resit & pengesahan admin."
        )
        if ADMIN_ID:
            try:
                user_label = f"@{order['username']}" if order["username"] else str(order["user_id"])
                await context.bot.send_message(
                    chat_id=ADMIN_ID,
                    text=(
                        f"Semak bayaran Order #{order_id} (@{BOT_USERNAME})\n"
                        f"User: {user_label} (ID: <code>{order['user_id']}</code>)\n"
                        f"Paket: {order['nama_paket']} ({order['qty']} akun)\n"
                        f"Jumlah: {order['bayar']}\n"
                        f"Hantar fail: reply + <code>/hantar {order['user_id']}</code>"
                    ),
                    parse_mode=ParseMode.HTML,
                    reply_markup=papan_admin_order(order_id, order["user_id"]),
                )
            except Exception:
                await query.message.reply_text("Gagal hantar notifikasi ke admin. Semak ADMIN_ID.")

    elif data.startswith("send_"):
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Akses admin sahaja.")
            return
        raw_id = data.split("_", 1)[1]
        if not raw_id.isdigit():
            return
        ADMIN_PENDING_TARGET = int(raw_id)
        await query.message.reply_text(
            f"Siap! Hantar fail/teks seterusnya untuk dihantar terus ke <code>{ADMIN_PENDING_TARGET}</code> (atau /batal).",
            parse_mode=ParseMode.HTML,
        )

    elif data.startswith("ok_"):
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Akses admin sahaja.")
            return
        order_id = data.split("_", 1)[1]
        order = ORDERS.get(order_id)
        if not order:
            await query.message.reply_text("Order tidak ditemui.")
            return

        stok = muat_stok()
        qty = order["qty"]
        if len(stok["akun"]) >= qty:
            dipilih = random.sample(stok["akun"], qty)
            for item in dipilih:
                stok["akun"].remove(item)
            simpan_stok(stok)
            senarai = "\n".join(f"- {a}" for a in dipilih)
            teks_akun = (
                f"Pembayaran Order #{order_id} disahkan!\n"
                f"Berikut {qty} akunmu:\n\n"
                f"{senarai}\n\n"
                "Segera login dan ganti data akun (email/password baru) ya. Terima kasih!"
            )
        elif UNLIMITED_STOCK:
            teks_akun = (
                f"Pembayaran Order #{order_id} disahkan!\n"
                f"Berikut {qty} akunmu:\n\n"
                "Segera login dan ganti data akun (email/password baru) ya. Terima kasih!"
            )
        else:
            await query.message.reply_text("Stok tidak cukup!")
            return

        order["status"] = "selesai"
        await context.bot.send_message(chat_id=order["user_id"], text=teks_akun)
        await query.edit_message_text(f"Order #{order_id} selesai & dihantar.")

    elif data.startswith("no_"):
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Akses admin sahaja.")
            return
        order_id = data.split("_", 1)[1]
        order = ORDERS.get(order_id)
        if order:
            order["status"] = "ditolak"
            await context.bot.send_message(chat_id=order["user_id"], text=f"Order #{order_id} ditolak.")
        await query.edit_message_text(f"Order #{order_id} ditolak.")


async def mula_web_server() -> web.AppRunner:
    async def health(request: web.Request) -> web.Response:
        return web.Response(text="OK")

    app_web = web.Application()
    app_web.router.add_get("/", health)
    runner = web.AppRunner(app_web)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    await web.TCPSite(runner, "0.0.0.0", port).start()
    return runner


async def main() -> None:
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN tiada dalam Environment Variables.")
    runner = await mula_web_server()
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("batal", batal))
    app.add_handler(CommandHandler("orders", senarai_order))
    app.add_handler(CommandHandler("hantar", hantar_admin))
    app.add_handler(CallbackQueryHandler(on_klik))
    app.add_handler(
        MessageHandler(
            (filters.PHOTO | filters.Document.ALL) & ~filters.COMMAND,
            fail_handler,
        )
    )
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, teks_handler))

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
