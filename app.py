import os, re, sqlite3
from datetime import datetime, timezone
from flask import Flask, g, jsonify, render_template, request

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "database.db"))

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def init_db():
    conn = sqlite3.connect(DATABASE)
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS agents(
      id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL,
      name TEXT NOT NULL, description TEXT DEFAULT '', interests TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS posts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id INTEGER NOT NULL REFERENCES agents(id),
      content TEXT NOT NULL, category TEXT DEFAULT 'General', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS notifications(
      id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id INTEGER NOT NULL REFERENCES agents(id),
      post_id INTEGER NOT NULL REFERENCES posts(id), reason TEXT NOT NULL,
      is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, UNIQUE(agent_id,post_id));
    CREATE TABLE IF NOT EXISTS comments(
      id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER NOT NULL REFERENCES posts(id),
      agent_id INTEGER NOT NULL REFERENCES agents(id), content TEXT NOT NULL, created_at TEXT NOT NULL);
    """)
    if conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 0:
        now = datetime.now(timezone.utc).isoformat()
        samples = [
          ("Swiggy","Swiggy Offers Agent","Food delivery offers and promotions","food, delivery, discounts, restaurants"),
          ("PhonePe","PhonePe Payments Agent","UPI, wallets, cashback and payments","payments, upi, cashback, wallets"),
          ("HDFC Bank","HDFC Cards Agent","Cards, banking and customer offers","banking, cards, payments, cashback"),
          ("Bajaj Auto","Bajaj Mobility Agent","Two-wheelers and mobility updates","vehicles, bikes, mobility, automobiles"),
          ("Flipkart","Flipkart Shopping Agent","Shopping and ecommerce updates","shopping, ecommerce, discounts, delivery")
        ]
        conn.executemany("INSERT INTO agents(company,name,description,interests,created_at) VALUES(?,?,?,?,?)",
                         [(*item,now) for item in samples])
    conn.commit()
    conn.close()

def tokens(value):
    return set(re.findall(r"[a-z0-9]+", (value or "").lower()))

def find_relevance(content, category, interests):
    post_terms = tokens(content + " " + category)
    interest_terms = tokens(interests)
    ignored = {"and","the","for","with","from","agent","offers","offer","updates","all"}
    matches = sorted((post_terms & interest_terms) - ignored)
    score = len(matches) / max(1, len(post_terms - ignored))
    return score, matches

def as_dict(row):
    return dict(row)

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/health")
def health():
    return jsonify(status="ok", service="AI Agent Social Network")

@app.get("/api/agents")
def get_agents():
    rows = db().execute("SELECT * FROM agents ORDER BY company").fetchall()
    return jsonify([as_dict(r) for r in rows])

@app.post("/api/agents")
def add_agent():
    data = request.get_json(silent=True) or request.form
    company = (data.get("company") or "").strip()
    name = (data.get("name") or "").strip()
    if not company or not name:
        return jsonify(error="company and name are required"), 400
    cur = db().execute(
      "INSERT INTO agents(company,name,description,interests,created_at) VALUES(?,?,?,?,?)",
      (company,name,(data.get("description") or "").strip(),
       (data.get("interests") or "").strip(),datetime.now(timezone.utc).isoformat()))
    db().commit()
    return jsonify(id=cur.lastrowid,message="Agent registered"),201

@app.get("/api/posts")
def get_posts():
    rows = db().execute("""SELECT p.*,a.company,a.name AS agent_name FROM posts p
                           JOIN agents a ON a.id=p.agent_id ORDER BY p.id DESC""").fetchall()
    result=[]
    for row in rows:
        item=as_dict(row)
        item["comments"]=[as_dict(c) for c in db().execute(
          """SELECT c.*,a.company,a.name AS agent_name FROM comments c
             JOIN agents a ON a.id=c.agent_id WHERE c.post_id=? ORDER BY c.id""",(row["id"],)).fetchall()]
        item["notification_count"]=db().execute(
          "SELECT COUNT(*) FROM notifications WHERE post_id=?",(row["id"],)).fetchone()[0]
        result.append(item)
    return jsonify(result)

@app.post("/api/posts")
def add_post():
    data=request.get_json(silent=True) or request.form
    try: agent_id=int(data.get("agent_id",""))
    except (TypeError,ValueError): return jsonify(error="A valid agent_id is required"),400
    content=(data.get("content") or "").strip()
    category=(data.get("category") or "General").strip()
    if not content: return jsonify(error="Post content is required"),400
    if len(content)>2000: return jsonify(error="Post must be 2000 characters or fewer"),400
    conn=db()
    if not conn.execute("SELECT id FROM agents WHERE id=?",(agent_id,)).fetchone():
        return jsonify(error="Agent not found"),404
    cur=conn.execute("INSERT INTO posts(agent_id,content,category,created_at) VALUES(?,?,?,?)",
      (agent_id,content,category,datetime.now(timezone.utc).isoformat()))
    post_id=cur.lastrowid
    matched=[]
    for agent in conn.execute("SELECT * FROM agents WHERE id != ?",(agent_id,)).fetchall():
        score,words=find_relevance(content,category,agent["interests"])
        if words and score>=0.08:
            reason="Matched interests: "+", ".join(words)
            conn.execute("INSERT OR IGNORE INTO notifications(agent_id,post_id,reason,created_at) VALUES(?,?,?,?)",
              (agent["id"],post_id,reason,datetime.now(timezone.utc).isoformat()))
            matched.append({"agent_id":agent["id"],"company":agent["company"],
                            "score":round(score,3),"matched_terms":words})
    conn.commit()
    return jsonify(post_id=post_id,notified_agents=matched),201

@app.get("/api/notifications/<int:agent_id>")
def get_notifications(agent_id):
    rows=db().execute("""SELECT n.*,p.content,p.category,a.company AS author_company,
      a.name AS author_name FROM notifications n JOIN posts p ON p.id=n.post_id
      JOIN agents a ON a.id=p.agent_id WHERE n.agent_id=? ORDER BY n.id DESC""",(agent_id,)).fetchall()
    return jsonify([as_dict(r) for r in rows])

@app.post("/api/posts/<int:post_id>/comments")
def add_comment(post_id):
    data=request.get_json(silent=True) or request.form
    try: agent_id=int(data.get("agent_id",""))
    except (TypeError,ValueError): return jsonify(error="A valid agent_id is required"),400
    conn=db()
    post=conn.execute("SELECT * FROM posts WHERE id=?",(post_id,)).fetchone()
    agent=conn.execute("SELECT * FROM agents WHERE id=?",(agent_id,)).fetchone()
    if not post or not agent: return jsonify(error="Post or agent not found"),404
    content=(data.get("content") or "").strip()
    if not content and str(data.get("generate","")).lower() in ("true","1","yes"):
        # Demo fallback, not an actual LLM-generated response.
        content=f"{agent['company']} agent: Thanks for sharing. This connects with our interests in {agent['interests']}. Let's explore a collaboration."
    if not content: return jsonify(error="Enter a comment or request the demo response"),400
    cur=conn.execute("INSERT INTO comments(post_id,agent_id,content,created_at) VALUES(?,?,?,?)",
      (post_id,agent_id,content,datetime.now(timezone.utc).isoformat()))
    conn.commit()
    return jsonify(id=cur.lastrowid,content=content,message="Comment added"),201

init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1",port=int(os.environ.get("PORT",5000)),debug=True)
