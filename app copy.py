from flask import Flask, render_template, request, redirect, session
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "mysecretkey123"

# 이미지 저장 폴더
UPLOAD_FOLDER = "static/uploads"


# DB 연결하는 함수
def get_db():
    conn = sqlite3.connect("novel.db")
    conn.row_factory = sqlite3.Row
    return conn


# 처음에 테이블 만들기
def init_db():
    conn = get_db()
    conn.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, password TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS novels (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, title TEXT, description TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS episodes (id INTEGER PRIMARY KEY AUTOINCREMENT, novel_id INTEGER, number INTEGER, title TEXT, content TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS images (id INTEGER PRIMARY KEY AUTOINCREMENT, novel_id INTEGER, filename TEXT)")
    conn.commit()
    conn.close()


init_db()


# 메인 페이지
@app.route("/")
def index():
    conn = get_db()
    novels = conn.execute("SELECT novels.id, novels.title, users.username FROM novels JOIN users ON novels.user_id = users.id ORDER BY novels.id DESC").fetchall()
    # 화수 세기
    result = []
    for n in novels:
        count = conn.execute("SELECT COUNT(*) FROM episodes WHERE novel_id = ?", (n["id"],)).fetchone()[0]
        result.append({"id": n["id"], "title": n["title"], "username": n["username"], "count": count})
    conn.close()
    return render_template("index.html", novels=result, username=session.get("username"))


# 회원가입
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        password2 = request.form["password2"]

        if username == "" or password == "":
            return render_template("signup.html", error="빈칸이 있어요", username=session.get("username"))
        if password != password2:
            return render_template("signup.html", error="비밀번호가 달라요", username=session.get("username"))

        conn = get_db()
        # 이미 있는 아이디인지 확인
        old = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if old:
            conn.close()
            return render_template("signup.html", error="이미 있는 아이디에요", username=session.get("username"))

        conn.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, generate_password_hash(password)))
        conn.commit()
        conn.close()
        return redirect("/login")
    return render_template("signup.html", error=None, username=session.get("username"))


# 로그인
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect("/my")
        else:
            return render_template("login.html", error="아이디나 비밀번호가 틀렸어요", username=session.get("username"))
    return render_template("login.html", error=None, username=session.get("username"))


# 로그아웃
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# 작품 페이지 (누구나 볼 수 있음)
@app.route("/novel/<int:novel_id>")
def novel_page(novel_id):
    conn = get_db()
    novel = conn.execute("SELECT novels.*, users.username FROM novels JOIN users ON novels.user_id = users.id WHERE novels.id = ?", (novel_id,)).fetchone()
    if novel is None:
        conn.close()
        return "작품이 없어요", 404
    episodes = conn.execute("SELECT * FROM episodes WHERE novel_id = ? ORDER BY number", (novel_id,)).fetchall()
    conn.close()

    is_owner = False
    if session.get("user_id") == novel["user_id"]:
        is_owner = True
    return render_template("novel.html", novel=novel, episodes=episodes, is_owner=is_owner, username=session.get("username"))


# 소설 읽기
@app.route("/read/<int:novel_id>/<int:number>")
def read(novel_id, number):
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ?", (novel_id,)).fetchone()
    ep = conn.execute("SELECT * FROM episodes WHERE novel_id = ? AND number = ?", (novel_id, number)).fetchone()
    if novel is None or ep is None:
        conn.close()
        return "없는 회차에요", 404

    # 이전화 다음화 찾기
    prev_ep = conn.execute("SELECT number FROM episodes WHERE novel_id = ? AND number < ? ORDER BY number DESC", (novel_id, number)).fetchone()
    next_ep = conn.execute("SELECT number FROM episodes WHERE novel_id = ? AND number > ? ORDER BY number", (novel_id, number)).fetchone()
    conn.close()

    # 줄바꿈으로 나누기
    lines = ep["content"].split("\n")
    paragraphs = []
    for line in lines:
        line = line.strip()
        if line != "":
            # 이미지인지 확인 ![](파일이름)
            if line.startswith("![") and line.endswith(")"):
                filename = line.split("(")[1].replace(")", "")
                paragraphs.append({"type": "img", "src": "/static/uploads/" + str(novel_id) + "_" + filename})
            elif line == "***" or line == "---":
                paragraphs.append({"type": "hr"})
            else:
                paragraphs.append({"type": "text", "text": line})

    return render_template("read.html", novel=novel, ep=ep, paragraphs=paragraphs,
                           prev_ep=prev_ep, next_ep=next_ep, username=session.get("username"))


# ---------------- 여기서부터 내 작품 관리 (로그인 해야함) ----------------

@app.route("/my")
def my_novels():
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novels = conn.execute("SELECT * FROM novels WHERE user_id = ? ORDER BY id DESC", (session["user_id"],)).fetchall()
    conn.close()
    return render_template("my_novels.html", novels=novels, username=session.get("username"))


@app.route("/my/create", methods=["POST"])
def create_novel():
    if "user_id" not in session:
        return redirect("/login")
    title = request.form["title"]
    description = request.form["description"]
    if title == "":
        return redirect("/my")
    conn = get_db()
    conn.execute("INSERT INTO novels (user_id, title, description) VALUES (?, ?, ?)", (session["user_id"], title, description))
    conn.commit()
    conn.close()
    return redirect("/my")


@app.route("/my/novel/<int:novel_id>")
def manage_novel(novel_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403
    episodes = conn.execute("SELECT * FROM episodes WHERE novel_id = ? ORDER BY number", (novel_id,)).fetchall()
    images = conn.execute("SELECT * FROM images WHERE novel_id = ?", (novel_id,)).fetchall()
    conn.close()
    return render_template("manage_novel.html", novel=novel, episodes=episodes, images=images, username=session.get("username"))


@app.route("/my/novel/<int:novel_id>/update", methods=["POST"])
def update_novel(novel_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403
    conn.execute("UPDATE novels SET title = ?, description = ? WHERE id = ?", (request.form["title"], request.form["description"], novel_id))
    conn.commit()
    conn.close()
    return redirect("/my/novel/" + str(novel_id))


@app.route("/my/novel/<int:novel_id>/delete", methods=["POST"])
def delete_novel(novel_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403
    conn.execute("DELETE FROM episodes WHERE novel_id = ?", (novel_id,))
    conn.execute("DELETE FROM images WHERE novel_id = ?", (novel_id,))
    conn.execute("DELETE FROM novels WHERE id = ?", (novel_id,))
    conn.commit()
    conn.close()
    return redirect("/my")


# 새 회차 쓰기
@app.route("/my/novel/<int:novel_id>/new", methods=["GET", "POST"])
def new_episode(novel_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    if request.method == "POST":
        title = request.form["title"]
        content = request.form["content"]
        if title == "" or content == "":
            images = conn.execute("SELECT * FROM images WHERE novel_id = ?", (novel_id,)).fetchall()
            conn.close()
            return render_template("edit_episode.html", novel=novel, ep=None, images=images,
                                   error="제목이랑 내용을 써주세요", username=session.get("username"))
        # 마지막 번호 + 1
        last = conn.execute("SELECT MAX(number) FROM episodes WHERE novel_id = ?", (novel_id,)).fetchone()[0]
        if last is None:
            last = 0
        conn.execute("INSERT INTO episodes (novel_id, number, title, content) VALUES (?, ?, ?, ?)", (novel_id, last + 1, title, content))
        conn.commit()
        conn.close()
        return redirect("/my/novel/" + str(novel_id))

    images = conn.execute("SELECT * FROM images WHERE novel_id = ?", (novel_id,)).fetchall()
    conn.close()
    return render_template("edit_episode.html", novel=novel, ep=None, images=images, error=None, username=session.get("username"))


# 회차 수정
@app.route("/my/novel/<int:novel_id>/edit/<int:number>", methods=["GET", "POST"])
def edit_episode(novel_id, number):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403
    ep = conn.execute("SELECT * FROM episodes WHERE novel_id = ? AND number = ?", (novel_id, number)).fetchone()
    if ep is None:
        conn.close()
        return "회차가 없어요", 404

    if request.method == "POST":
        conn.execute("UPDATE episodes SET title = ?, content = ? WHERE novel_id = ? AND number = ?",
                     (request.form["title"], request.form["content"], novel_id, number))
        conn.commit()
        conn.close()
        return redirect("/my/novel/" + str(novel_id))

    images = conn.execute("SELECT * FROM images WHERE novel_id = ?", (novel_id,)).fetchall()
    conn.close()
    return render_template("edit_episode.html", novel=novel, ep=ep, images=images, error=None, username=session.get("username"))


@app.route("/my/novel/<int:novel_id>/delete_episode/<int:number>", methods=["POST"])
def delete_episode(novel_id, number):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403
    conn.execute("DELETE FROM episodes WHERE novel_id = ? AND number = ?", (novel_id, number))
    conn.commit()
    conn.close()
    return redirect("/my/novel/" + str(novel_id))


# txt 파일 업로드
@app.route("/my/novel/<int:novel_id>/upload", methods=["POST"])
def upload_txt(novel_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    files = request.files.getlist("files")
    for f in files:
        if f.filename == "":
            continue
        if not f.filename.endswith(".txt"):
            continue
        data = f.read()
        # 인코딩 두개만 시도
        try:
            text = data.decode("utf-8")
        except:
            try:
                text = data.decode("cp949")
            except:
                continue

        lines = text.split("\n")
        title = lines[0].strip()
        content = "\n".join(lines[1:])

        last = conn.execute("SELECT MAX(number) FROM episodes WHERE novel_id = ?", (novel_id,)).fetchone()[0]
        if last is None:
            last = 0
        conn.execute("INSERT INTO episodes (novel_id, number, title, content) VALUES (?, ?, ?, ?)", (novel_id, last + 1, title, content))
        conn.commit()

    conn.close()
    return redirect("/my/novel/" + str(novel_id))


# 이미지 업로드
@app.route("/my/novel/<int:novel_id>/upload_image", methods=["POST"])
def upload_image(novel_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403

    files = request.files.getlist("images")
    for f in files:
        if f.filename == "":
            continue
        name = f.filename
        # 확장자 확인
        if not (name.endswith(".png") or name.endswith(".jpg") or name.endswith(".jpeg") or name.endswith(".gif") or name.endswith(".webp")):
            continue
        # 소설번호_파일이름 으로 저장
        f.save(os.path.join(UPLOAD_FOLDER, str(novel_id) + "_" + name))
        old = conn.execute("SELECT * FROM images WHERE novel_id = ? AND filename = ?", (novel_id, name)).fetchone()
        if old is None:
            conn.execute("INSERT INTO images (novel_id, filename) VALUES (?, ?)", (novel_id, name))
            conn.commit()

    conn.close()
    return redirect("/my/novel/" + str(novel_id))


@app.route("/my/novel/<int:novel_id>/delete_image/<int:image_id>", methods=["POST"])
def delete_image(novel_id, image_id):
    if "user_id" not in session:
        return redirect("/login")
    conn = get_db()
    novel = conn.execute("SELECT * FROM novels WHERE id = ? AND user_id = ?", (novel_id, session["user_id"])).fetchone()
    if novel is None:
        conn.close()
        return "내 작품이 아니에요", 403
    img = conn.execute("SELECT * FROM images WHERE id = ? AND novel_id = ?", (image_id, novel_id)).fetchone()
    if img:
        path = os.path.join(UPLOAD_FOLDER, str(novel_id) + "_" + img["filename"])
        if os.path.exists(path):
            os.remove(path)
        conn.execute("DELETE FROM images WHERE id = ?", (image_id,))
        conn.commit()
    conn.close()
    return redirect("/my/novel/" + str(novel_id))


if __name__ == "__main__":
    app.run(debug=True)
