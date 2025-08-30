
import os
import json
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from flask import Flask, render_template, request, redirect, url_for, flash, session

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret")

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
PLAYERS_FILE = os.path.join(DATA_DIR, "players.json")
PAYMENTS_FILE = os.path.join(DATA_DIR, "payments.json")
REGS_FILE = os.path.join(DATA_DIR, "registrations.json")
TOURN_FILE = os.path.join(DATA_DIR, "tournaments.json")

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")  # change in production!
PAY_NUMBERS = {
    "easypaisa": os.environ.get("PAY_EASYPaisa", "03345563736"),
    "jazzcash": os.environ.get("PAY_JAZZCASH", "03345563736"),
    "upaisa": os.environ.get("PAY_UPAISA", "03345563736"),
}

COIN_RATE = 1  # 1 PKR = 1 coin (you can change later)
PENDING_WINDOW_HOURS = int(os.environ.get("PENDING_WINDOW_HOURS", "12"))

def _ensure_files():
    for path, default in [
        (PLAYERS_FILE, {}),
        (PAYMENTS_FILE, {}),
        (REGS_FILE, {}),
        (TOURN_FILE, {}),
    ]:
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(default, f, indent=2)

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)

def utcnow_iso():
    return datetime.now(timezone.utc).isoformat()

@app.before_first_request
def init_data():
    _ensure_files()
    # seed tournaments if empty
    tours = load_json(TOURN_FILE)
    if not tours:
        tours = {
            "t1": {
                "id": "t1",
                "game": "PUBG Mobile",
                "title": "PUBG Squad - Evening Scrims",
                "entry_coins": 50,
                "prize_pool": "10,000 PKR",
                "schedule": "Daily 8:00 PM PKT",
                "max_players": 100,
                "status": "open"
            },
            "t2": {
                "id": "t2",
                "game": "Free Fire",
                "title": "Free Fire Classic",
                "entry_coins": 30,
                "prize_pool": "5,000 PKR",
                "schedule": "Mon/Wed/Fri 9:00 PM PKT",
                "max_players": 48,
                "status": "open"
            },
            "t3": {
                "id": "t3",
                "game": "Call of Duty Mobile",
                "title": "CODM Ranked Faceoff",
                "entry_coins": 40,
                "prize_pool": "7,500 PKR",
                "schedule": "Sat/Sun 6:00 PM PKT",
                "max_players": 50,
                "status": "open"
            }
        }
        save_json(TOURN_FILE, tours)

# ---------------------- Public Routes ----------------------

@app.route("/")
def home():
    tours = load_json(TOURN_FILE)
    return render_template("index.html", tours=list(tours.values()))

@app.route("/tournaments")
def tournaments():
    tours = load_json(TOURN_FILE)
    return render_template("tournaments.html", tours=list(tours.values()))

@app.route("/register/<tid>", methods=["GET", "POST"])
def register(tid):
    tours = load_json(TOURN_FILE)
    tour = tours.get(tid)
    if not tour:
        flash("Tournament not found.", "error")
        return redirect(url_for("tournaments"))

    if request.method == "POST":
        name = request.form.get("name","").strip()
        game_id = request.form.get("game_id","").strip()
        phone = request.form.get("phone","").strip()
        email = request.form.get("email","").strip()

        if not name or not game_id or not phone:
            flash("Name, Game ID, and Phone are required.", "error")
            return redirect(request.url)

        # load data
        players = load_json(PLAYERS_FILE)
        regs = load_json(REGS_FILE)

        # ensure player
        p = players.get(phone) or {
            "phone": phone,
            "name": name,
            "email": email,
            "coins": 0,
            "created": utcnow_iso()
        }
        # update name/email if changed
        p["name"] = name
        if email:
            p["email"] = email
        players[phone] = p
        save_json(PLAYERS_FILE, players)

        # check coins
        entry = int(tour.get("entry_coins", 0))
        if p.get("coins", 0) < entry:
            # not enough coins → ask to buy
            session["pending_join"] = {"tid": tid, "phone": phone}
            flash(f"Not enough coins. {entry} coins required. Please buy coins.", "warning")
            return redirect(url_for("buy_coins"))

        # deduct and register
        p["coins"] -= entry
        save_json(PLAYERS_FILE, players)

        rid = str(uuid4())
        regs[rid] = {
            "id": rid,
            "tid": tid,
            "tournament_title": tour["title"],
            "phone": phone,
            "player_name": name,
            "game_id": game_id,
            "status": "registered",
            "room_id": None,
            "created": utcnow_iso()
        }
        save_json(REGS_FILE, regs)

        flash("Registered! You will get Room ID when match is ready.", "success")
        return redirect(url_for("registration_detail", rid=rid))

    return render_template("register.html", tour=tour)

@app.route("/registration/<rid>")
def registration_detail(rid):
    regs = load_json(REGS_FILE)
    r = regs.get(rid)
    if not r:
        flash("Registration not found.", "error")
        return redirect(url_for("tournaments"))
    # fetch player for coin/view
    players = load_json(PLAYERS_FILE)
    player = players.get(r["phone"], {})
    return render_template("registration_detail.html", reg=r, player=player)

@app.route("/buy-coins", methods=["GET","POST"])
def buy_coins():
    expire_hours = PENDING_WINDOW_HOURS
    if request.method == "POST":
        phone = request.form.get("phone","").strip()
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip()
        method = request.form.get("method","easypaisa")
        amount = int(request.form.get("amount","0") or "0")
        txn_id = request.form.get("txn_id","").strip()

        if not phone or not name or amount <= 0:
            flash("Name, Phone and valid amount are required.", "error")
            return redirect(request.url)

        players = load_json(PLAYERS_FILE)
        payments = load_json(PAYMENTS_FILE)

        # ensure player
        p = players.get(phone) or {
            "phone": phone,
            "name": name,
            "email": email,
            "coins": 0,
            "created": utcnow_iso()
        }
        p["name"] = name
        if email:
            p["email"] = email
        players[phone] = p
        save_json(PLAYERS_FILE, players)

        pid = str(uuid4())
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=expire_hours)

        payments[pid] = {
            "id": pid,
            "phone": phone,
            "name": name,
            "email": email,
            "method": method,
            "amount_pkr": amount,
            "expected_coins": amount * COIN_RATE,
            "txn_id": txn_id,
            "status": "pending",
            "created": now.isoformat(),
            "expires_at": expires_at.isoformat()
        }
        save_json(PAYMENTS_FILE, payments)

        return redirect(url_for("payment_status", pid=pid))

    return render_template("payment.html", pay_numbers=PAY_NUMBERS, rate=COIN_RATE, window_hours=expire_hours)

@app.route("/payment/<pid>")
def payment_status(pid):
    payments = load_json(PAYMENTS_FILE)
    p = payments.get(pid)
    if not p:
        flash("Payment not found.", "error")
        return redirect(url_for("home"))

    # remaining seconds for countdown
    now = datetime.now(timezone.utc)
    exp = datetime.fromisoformat(p["expires_at"])
    remaining = max(0, int((exp - now).total_seconds()))

    return render_template("success.html", p=p, remaining=remaining, pay_numbers=PAY_NUMBERS)

@app.route("/room/<rid>")
def room_view(rid):
    regs = load_json(REGS_FILE)
    r = regs.get(rid)
    if not r:
        flash("Registration not found.", "error")
        return redirect(url_for("tournaments"))
    return render_template("roomid.html", reg=r)

@app.route("/profile", methods=["GET"])
def profile():
    phone = request.args.get("phone","").strip()
    if not phone:
        return render_template("profile_lookup.html")

    players = load_json(PLAYERS_FILE)
    payments = load_json(PAYMENTS_FILE)
    regs = load_json(REGS_FILE)

    p = players.get(phone)
    if not p:
        flash("Player not found.", "warning")
        return render_template("profile_lookup.html")

    my_payments = [x for x in payments.values() if x["phone"] == phone]
    my_regs = [x for x in regs.values() if x["phone"] == phone]

    return render_template("profile.html", player=p, payments=my_payments, regs=my_regs)

# ---------------------- Admin ----------------------

@app.route("/admin", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        pw = request.form.get("password","")
        if pw == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin_dashboard"))
        flash("Wrong password.", "error")
    return render_template("admin_login.html")

def require_admin():
    if not session.get("admin"):
        return False
    return True

@app.route("/admin/dashboard")
def admin_dashboard():
    if not require_admin():
        return redirect(url_for("admin_login"))
    players = load_json(PLAYERS_FILE)
    payments = load_json(PAYMENTS_FILE)
    regs = load_json(REGS_FILE)
    tours = load_json(TOURN_FILE)
    pending = [x for x in payments.values() if x["status"] == "pending"]
    return render_template("admin.html",
                           players=players, payments=pending, regs=list(regs.values()),
                           tours=list(tours.values()), coin_rate=COIN_RATE)

@app.route("/admin/approve-payment/<pid>", methods=["POST"])
def approve_payment(pid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    payments = load_json(PAYMENTS_FILE)
    players = load_json(PLAYERS_FILE)
    p = payments.get(pid)
    if p and p["status"] == "pending":
        coins = int(p["expected_coins"])
        ph = p["phone"]
        if ph in players:
            players[ph]["coins"] = int(players[ph].get("coins",0)) + coins
            save_json(PLAYERS_FILE, players)
            p["status"] = "approved"
            payments[pid] = p
            save_json(PAYMENTS_FILE, payments)
            flash(f"Approved payment. Added {coins} coins to {ph}.", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/reject-payment/<pid>", methods=["POST"])
def reject_payment(pid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    payments = load_json(PAYMENTS_FILE)
    p = payments.get(pid)
    if p and p["status"] == "pending":
        p["status"] = "rejected"
        payments[pid] = p
        save_json(PAYMENTS_FILE, payments)
        flash("Payment rejected.", "warning")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/set-room/<rid>", methods=["POST"])
def set_room(rid):
    if not require_admin():
        return redirect(url_for("admin_login"))
    regs = load_json(REGS_FILE)
    r = regs.get(rid)
    if r:
        room_id = request.form.get("room_id","").strip()
        r["room_id"] = room_id or None
        r["status"] = "room_ready" if room_id else "registered"
        regs[rid] = r
        save_json(REGS_FILE, regs)
        flash("Room updated.", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
