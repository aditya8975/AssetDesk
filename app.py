"""IT Helpdesk & Asset Management System (Flask + SQLite)."""
import os, secrets, sqlite3
from datetime import datetime, timedelta, date
from flask import Flask, g, render_template, request, redirect, url_for, flash, session, abort

STATUSES = ["Open", "In Progress", "On Hold", "Resolved", "Closed"]
PRIORITIES = ["Critical", "High", "Medium", "Low"]
SLA_HOURS = {"Critical": 4, "High": 8, "Medium": 24, "Low": 72}
ASSET_STATUSES = ["In Use", "In Stock", "In Repair", "Retired"]
ASSET_TYPES = ["Laptop", "Desktop", "Server", "Printer", "Network", "Phone", "Monitor", "Other"]
MAINT_TYPES = ["Preventive", "Repair", "Upgrade", "Inspection"]
CATEGORIES = ["Hardware", "Software", "Network", "Account & Access", "Email", "Security", "Other"]
FMT = "%Y-%m-%d %H:%M"
BASE = os.path.dirname(os.path.abspath(__file__))


def now():
    return datetime.now().strftime(FMT)


def create_app(db_path=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", "dev-change-me"),
                      DATABASE=db_path or os.path.join(BASE, "instance", "helpdesk.db"))
    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys=ON")
        return g.db

    def q(sql, args=(), one=False):
        cur = db().execute(sql, args)
        return cur.fetchone() if one else cur.fetchall()

    def run(sql, args=()):
        cur = db().execute(sql, args)
        db().commit()
        return cur.lastrowid

    @app.teardown_appcontext
    def close(_):
        d = g.pop("db", None)
        if d:
            d.close()

    with app.app_context():
        db().executescript(open(os.path.join(BASE, "schema.sql")).read())
        if not q("SELECT 1 FROM categories LIMIT 1"):
            seed(db())

    # ---- security: CSRF token on every POST ----
    @app.before_request
    def csrf():
        if request.method == "POST" and (not session.get("_csrf") or request.form.get("_csrf") != session["_csrf"]):
            abort(400, "Invalid CSRF token")

    @app.context_processor
    def inject():
        session.setdefault("_csrf", secrets.token_hex(16))
        return dict(csrf_token=session["_csrf"], STATUSES=STATUSES, PRIORITIES=PRIORITIES, ASSET_STATUSES=ASSET_STATUSES,
                    ASSET_TYPES=ASSET_TYPES, MAINT_TYPES=MAINT_TYPES,
                    categories=q("SELECT * FROM categories ORDER BY name"), techs=q("SELECT * FROM users ORDER BY name"))

    def enrich(row):
        t = dict(row)
        t["due"] = (datetime.strptime(t["created_at"], FMT) + timedelta(hours=SLA_HOURS[t["priority"]])).strftime(FMT)
        t["overdue"] = t["status"] not in ("Resolved", "Closed") and now() > t["due"]
        return t

    TSQL = ("SELECT t.*, c.name cat, u.name tech, a.tag asset_tag FROM tickets t JOIN categories c ON c.id=t.category_id "
            "LEFT JOIN users u ON u.id=t.assignee_id LEFT JOIN assets a ON a.id=t.asset_id")

    @app.route("/")
    def dashboard():
        today = date.today().isoformat()
        soon = (date.today() + timedelta(days=60)).isoformat()
        open_t = [enrich(r) for r in q(TSQL + " WHERE t.status NOT IN ('Resolved','Closed')")]
        stats = dict(
            open=len(open_t), overdue=sum(t["overdue"] for t in open_t),
            unassigned=sum(t["assignee_id"] is None for t in open_t),
            critical=sum(t["priority"] == "Critical" for t in open_t))
        by_status = q("SELECT status, COUNT(*) n FROM tickets GROUP BY status")
        by_cat = q("SELECT c.name, COUNT(*) n FROM tickets t JOIN categories c ON c.id=t.category_id GROUP BY c.name ORDER BY n DESC")
        load = q("SELECT u.name, COUNT(t.id) n FROM users u LEFT JOIN tickets t ON t.assignee_id=u.id "
                 "AND t.status NOT IN ('Resolved','Closed') GROUP BY u.id ORDER BY n DESC")
        warranty = q("SELECT * FROM assets WHERE warranty_end BETWEEN ? AND ? AND status!='Retired' ORDER BY warranty_end", (today, soon))
        due = q("SELECT m.*, a.tag, a.name aname FROM maintenance m JOIN assets a ON a.id=m.asset_id "
                "WHERE m.next_due IS NOT NULL AND m.next_due!='' AND m.next_due<=? AND m.id=(SELECT MAX(id) FROM maintenance WHERE asset_id=m.asset_id) "
                "AND a.status!='Retired' ORDER BY m.next_due", (soon,))
        urgent = sorted(open_t, key=lambda t: (PRIORITIES.index(t["priority"]), t["created_at"]))[:6]
        return render_template("dashboard.html", stats=stats, by_status=by_status, by_cat=by_cat, load=load,
                               warranty=warranty, due=due, urgent=urgent, today=today)

    @app.route("/tickets")
    def tickets():
        sql, args = TSQL + " WHERE 1=1", []
        for col, key in (("t.status", "status"), ("t.priority", "priority"), ("t.category_id", "category"), ("t.assignee_id", "assignee")):
            if request.args.get(key):
                sql += f" AND {col}=?"
                args.append(request.args[key])
        if request.args.get("q"):
            sql += " AND (t.title LIKE ? OR t.requester LIKE ?)"
            args += [f"%{request.args['q']}%"] * 2
        sql += " ORDER BY CASE t.priority WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END, t.created_at DESC"
        return render_template("tickets.html", rows=[enrich(r) for r in q(sql, args)], f=request.args)

    @app.route("/tickets/new", methods=["GET", "POST"])
    def ticket_new():
        f = request.form
        if request.method == "POST":
            missing = [k for k in ("title", "description", "requester", "category_id", "priority") if not f.get(k, "").strip()]
            if missing or f["priority"] not in PRIORITIES:
                flash("Fill in title, description, requester, category and priority.", "error")
            else:
                ts = now()
                tid = run("INSERT INTO tickets(title,description,requester,category_id,priority,assignee_id,asset_id,created_at,updated_at) "
                          "VALUES(?,?,?,?,?,?,?,?,?)", (f["title"].strip(), f["description"].strip(), f["requester"].strip(), f["category_id"],
                          f["priority"], f.get("assignee_id") or None, f.get("asset_id") or None, ts, ts))
                run("INSERT INTO ticket_events(ticket_id,note,created_at) VALUES(?,?,?)", (tid, "Ticket created", ts))
                flash(f"Ticket #{tid} created.", "ok")
                return redirect(url_for("ticket_detail", tid=tid))
        return render_template("ticket_form.html", f=f, assets=q("SELECT id, tag, name FROM assets ORDER BY tag"))

    @app.route("/tickets/<int:tid>")
    def ticket_detail(tid):
        r = q(TSQL + " WHERE t.id=?", (tid,), one=True) or abort(404)
        return render_template("ticket_detail.html", t=enrich(r), events=q("SELECT * FROM ticket_events WHERE ticket_id=? ORDER BY id DESC", (tid,)))

    @app.route("/tickets/<int:tid>/update", methods=["POST"])
    def ticket_update(tid):
        old = q("SELECT * FROM tickets WHERE id=?", (tid,), one=True) or abort(404)
        f = request.form
        status, prio = f.get("status", old["status"]), f.get("priority", old["priority"])
        assignee = f.get("assignee_id") or None
        resolution = f.get("resolution", "").strip() or old["resolution"]
        if status not in STATUSES or prio not in PRIORITIES:
            abort(400)
        if status in ("Resolved", "Closed") and not resolution:
            flash("A resolution summary is required to resolve or close a ticket.", "error")
            return redirect(url_for("ticket_detail", tid=tid))
        ts, notes = now(), []
        if status != old["status"]: notes.append(f"Status: {old['status']} → {status}")
        if prio != old["priority"]: notes.append(f"Priority: {old['priority']} → {prio}")
        if str(assignee or "") != str(old["assignee_id"] or ""):
            nm = q("SELECT name FROM users WHERE id=?", (assignee,), one=True) if assignee else None
            notes.append(f"Assigned to {nm['name'] if nm else 'nobody'}")
        if f.get("note", "").strip(): notes.append("Note: " + f["note"].strip())
        resolved_at = old["resolved_at"] or (ts if status in ("Resolved", "Closed") else None)
        if status not in ("Resolved", "Closed"): resolved_at = None
        run("UPDATE tickets SET status=?,priority=?,assignee_id=?,resolution=?,resolved_at=?,updated_at=? WHERE id=?",
            (status, prio, assignee, resolution, resolved_at, ts, tid))
        for n in notes:
            run("INSERT INTO ticket_events(ticket_id,note,created_at) VALUES(?,?,?)", (tid, n, ts))
        flash("Ticket updated.", "ok")
        return redirect(url_for("ticket_detail", tid=tid))

    @app.route("/assets")
    def assets():
        sql, args = "SELECT * FROM assets WHERE 1=1", []
        for k in ("status", "type"):
            if request.args.get(k):
                sql += f" AND {k}=?"
                args.append(request.args[k])
        if request.args.get("q"):
            sql += " AND (tag LIKE ? OR name LIKE ? OR assigned_to LIKE ? OR serial LIKE ?)"
            args += [f"%{request.args['q']}%"] * 4
        return render_template("assets.html", rows=q(sql + " ORDER BY tag", args), f=request.args, today=date.today().isoformat())

    @app.route("/assets/new", methods=["GET", "POST"])
    def asset_new():
        f = request.form
        if request.method == "POST":
            if not f.get("tag", "").strip() or not f.get("name", "").strip() or f.get("type") not in ASSET_TYPES:
                flash("Asset tag, name and a valid type are required.", "error")
            elif q("SELECT 1 FROM assets WHERE tag=?", (f["tag"].strip(),), one=True):
                flash("That asset tag already exists.", "error")
            else:
                aid = run("INSERT INTO assets(tag,name,type,serial,status,assigned_to,location,purchase_date,warranty_end) VALUES(?,?,?,?,?,?,?,?,?)",
                          (f["tag"].strip(), f["name"].strip(), f["type"], f.get("serial"), f.get("status", "In Use"), f.get("assigned_to"),
                           f.get("location"), f.get("purchase_date") or None, f.get("warranty_end") or None))
                flash("Asset added.", "ok")
                return redirect(url_for("asset_detail", aid=aid))
        return render_template("asset_form.html", f=f)

    @app.route("/assets/<int:aid>")
    def asset_detail(aid):
        a = q("SELECT * FROM assets WHERE id=?", (aid,), one=True) or abort(404)
        return render_template("asset_detail.html", a=a, today=date.today().isoformat(),
                               history=q("SELECT * FROM maintenance WHERE asset_id=? ORDER BY performed_on DESC, id DESC", (aid,)),
                               rel=[enrich(r) for r in q(TSQL + " WHERE t.asset_id=? ORDER BY t.created_at DESC", (aid,))],
                               total=q("SELECT COALESCE(SUM(cost),0) s FROM maintenance WHERE asset_id=?", (aid,), one=True)["s"])

    @app.route("/assets/<int:aid>/status", methods=["POST"])
    def asset_status(aid):
        if request.form.get("status") not in ASSET_STATUSES: abort(400)
        run("UPDATE assets SET status=?, assigned_to=COALESCE(NULLIF(?,''), assigned_to) WHERE id=?", (request.form["status"], request.form.get("assigned_to"), aid))
        flash("Asset updated.", "ok")
        return redirect(url_for("asset_detail", aid=aid))

    @app.route("/assets/<int:aid>/maintenance", methods=["POST"])
    def maintenance_add(aid):
        q("SELECT 1 FROM assets WHERE id=?", (aid,), one=True) or abort(404)
        f = request.form
        try:
            cost = float(f.get("cost") or 0)
            if cost < 0: raise ValueError
        except ValueError:
            flash("Cost must be a positive number.", "error")
            return redirect(url_for("asset_detail", aid=aid))
        if f.get("type") not in MAINT_TYPES or not f.get("description", "").strip() or not f.get("performed_by", "").strip() or not f.get("performed_on"):
            flash("Type, description, technician and date are required.", "error")
            return redirect(url_for("asset_detail", aid=aid))
        run("INSERT INTO maintenance(asset_id,type,description,performed_by,performed_on,cost,next_due) VALUES(?,?,?,?,?,?,?)",
            (aid, f["type"], f["description"].strip(), f["performed_by"].strip(), f["performed_on"], cost, f.get("next_due") or None))
        flash("Maintenance logged.", "ok")
        return redirect(url_for("asset_detail", aid=aid))

    return app


def seed(conn):
    conn.executemany("INSERT INTO categories(name) VALUES(?)", [(c,) for c in CATEGORIES])
    conn.executemany("INSERT INTO users(name,email) VALUES(?,?)", [("Asha Patil", "asha@corp.local"), ("Rahul Mehta", "rahul@corp.local"), ("Neha Kulkarni", "neha@corp.local")])
    y = date.today().year
    conn.executemany("INSERT INTO assets(tag,name,type,serial,status,assigned_to,location,purchase_date,warranty_end) VALUES(?,?,?,?,?,?,?,?,?)", [
        ("LT-0001", "Dell Latitude 5440", "Laptop", "DL5440-A1", "In Use", "Priya Shah", "Pune HQ", f"{y-2}-03-10", f"{y+1}-03-10"),
        ("LT-0002", "MacBook Pro 14", "Laptop", "MBP14-77", "In Repair", "Amit Rao", "Pune HQ", f"{y-1}-06-01", f"{y+2}-06-01"),
        ("SV-0001", "HPE ProLiant DL380", "Server", "HPE-DL380-9", "In Use", "", "Server Room", f"{y-3}-01-15", (date.today() + timedelta(days=30)).isoformat()),
        ("PR-0001", "HP LaserJet M507", "Printer", "HPLJ-5071", "In Use", "", "2nd Floor", f"{y-4}-09-20", f"{y-1}-09-20")])
    conn.execute("INSERT INTO maintenance(asset_id,type,description,performed_by,performed_on,cost,next_due) VALUES(3,'Preventive','Firmware update and fan cleaning','Rahul Mehta',?,0,?)",
                 ((date.today() - timedelta(days=150)).isoformat(), (date.today() + timedelta(days=30)).isoformat()))
    ts = now()
    conn.execute("INSERT INTO tickets(title,description,requester,category_id,priority,assignee_id,asset_id,created_at,updated_at) VALUES('MacBook will not boot','Black screen after update.','Amit Rao',1,'High',1,2,?,?)", (ts, ts))
    conn.execute("INSERT INTO tickets(title,description,requester,category_id,priority,created_at,updated_at) VALUES('VPN drops every hour','Disconnects during calls.','Priya Shah',3,'Medium',?,?)", (ts, ts))
    conn.executemany("INSERT INTO ticket_events(ticket_id,note,created_at) VALUES(?,?,?)", [(1, "Ticket created", ts), (2, "Ticket created", ts)])
    conn.commit()


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1", port=int(os.environ.get("PORT", 5000)))
